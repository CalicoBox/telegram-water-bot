"""
任务调度器 - 支持Cron表达式和间隔调度
"""
import asyncio
import logging
from typing import Dict, List, Optional, Callable, Any
from datetime import datetime, timedelta
from dataclasses import dataclass, field
import uuid

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.events import EVENT_JOB_EXECUTED, EVENT_JOB_ERROR, JobExecutionEvent

from config_manager import TaskConfig, SchedulerConfig
from message_processor import MessageProcessor
from personal_sender import PersonalSender


@dataclass
class ScheduledTask:
    """调度任务"""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    config: TaskConfig = field(default_factory=TaskConfig)
    
    # 运行状态
    is_running: bool = False
    last_run: Optional[datetime] = None
    next_run: Optional[datetime] = None
    run_count: int = 0
    error_count: int = 0
    last_error: Optional[str] = None
    

class TaskScheduler:
    """
    任务调度器
    
    功能:
    - 支持Cron表达式调度
    - 支持间隔时间调度  
    - 任务状态管理
    - 错误处理和重试
    """
    
    def __init__(self, config: SchedulerConfig, 
                 sender: PersonalSender,
                 message_processor: MessageProcessor):
        self.config = config
        self.sender = sender
        self.message_processor = message_processor
        
        # 初始化调度器
        self.scheduler = AsyncIOScheduler(
            timezone=config.timezone,
            job_defaults={
                'coalesce': True,  # 合并相同任务
                'max_instances': 1,  # 每个任务最多同时运行1个实例
                'misfire_grace_time': 300  # 错过执行的宽限时间(秒)
            }
        )
        
        # 任务管理
        self.tasks: Dict[str, ScheduledTask] = {}
        self._is_running = False
        
        # 事件监听
        self.scheduler.add_listener(self._job_listener, 
                                  EVENT_JOB_EXECUTED | EVENT_JOB_ERROR)
        
        self.logger = logging.getLogger(__name__)
        
    async def start(self) -> bool:
        """
        启动调度器
        
        Returns:
            是否启动成功
        """
        try:
            if self._is_running:
                self.logger.warning("调度器已经在运行")
                return True
                
            if not self.config.enabled:
                self.logger.info("调度器已禁用，跳过启动")
                return False
                
            self.scheduler.start()
            self._is_running = True
            
            self.logger.info(f"任务调度器已启动 - 时区: {self.config.timezone}")
            return True
            
        except Exception as e:
            self.logger.error(f"启动调度器失败: {e}")
            return False
            
    async def stop(self) -> None:
        """停止调度器"""
        try:
            if not self._is_running:
                return
                
            self.scheduler.shutdown(wait=True)
            self._is_running = False
            
            self.logger.info("任务调度器已停止")
            
        except Exception as e:
            self.logger.error(f"停止调度器失败: {e}")
            
    def add_task(self, task_config: TaskConfig) -> str:
        """
        添加任务
        
        Args:
            task_config: 任务配置
            
        Returns:
            任务ID
        """
        try:
            # 创建任务对象
            task = ScheduledTask(config=task_config)
            
            # 添加到调度器
            if task_config.cron:
                # Cron调度
                trigger = CronTrigger.from_crontab(task_config.cron, 
                                                  timezone=self.config.timezone)
                self.scheduler.add_job(
                    func=self._execute_task,
                    trigger=trigger,
                    args=[task.id],
                    id=task.id,
                    name=task_config.name,
                    replace_existing=True
                )
                
            elif task_config.interval:
                # 间隔调度
                trigger = IntervalTrigger(seconds=task_config.interval,
                                        timezone=self.config.timezone)
                self.scheduler.add_job(
                    func=self._execute_task,
                    trigger=trigger,
                    args=[task.id],
                    id=task.id,
                    name=task_config.name,
                    replace_existing=True
                )
            else:
                raise ValueError("任务必须设置 cron 或 interval")
                
            # 保存任务
            self.tasks[task.id] = task
            
            # 更新下次运行时间
            job = self.scheduler.get_job(task.id)
            if job and job.next_run_time:
                task.next_run = job.next_run_time.replace(tzinfo=None)
                
            self.logger.info(f"已添加任务: {task_config.name} ({task.id})")
            return task.id
            
        except Exception as e:
            self.logger.error(f"添加任务失败: {e}")
            raise
            
    def remove_task(self, task_id: str) -> bool:
        """
        移除任务
        
        Args:
            task_id: 任务ID
            
        Returns:
            是否成功移除
        """
        try:
            if task_id not in self.tasks:
                self.logger.warning(f"任务不存在: {task_id}")
                return False
                
            # 从调度器移除
            self.scheduler.remove_job(task_id)
            
            # 从任务列表移除
            task = self.tasks.pop(task_id)
            
            self.logger.info(f"已移除任务: {task.config.name} ({task_id})")
            return True
            
        except Exception as e:
            self.logger.error(f"移除任务失败: {e}")
            return False
            
    def enable_task(self, task_id: str) -> bool:
        """启用任务"""
        try:
            if task_id not in self.tasks:
                return False
                
            self.scheduler.resume_job(task_id)
            self.tasks[task_id].config.enabled = True
            
            self.logger.info(f"已启用任务: {task_id}")
            return True
            
        except Exception as e:
            self.logger.error(f"启用任务失败: {e}")
            return False
            
    def disable_task(self, task_id: str) -> bool:
        """禁用任务"""
        try:
            if task_id not in self.tasks:
                return False
                
            self.scheduler.pause_job(task_id)
            self.tasks[task_id].config.enabled = False
            
            self.logger.info(f"已禁用任务: {task_id}")
            return True
            
        except Exception as e:
            self.logger.error(f"禁用任务失败: {e}")
            return False
            
    async def _execute_task(self, task_id: str) -> None:
        """
        执行任务
        
        Args:
            task_id: 任务ID
        """
        if task_id not in self.tasks:
            self.logger.error(f"任务不存在: {task_id}")
            return
            
        task = self.tasks[task_id]
        
        if not task.config.enabled:
            self.logger.debug(f"任务已禁用，跳过执行: {task.config.name}")
            return
            
        if task.is_running:
            self.logger.warning(f"任务正在执行中，跳过: {task.config.name}")
            return
            
        try:
            task.is_running = True
            task.run_count += 1
            
            self.logger.info(f"开始执行任务: {task.config.name}")
            
            # 加载消息
            messages = await self.message_processor.load_messages(
                task.config.message_file,
                task.config.template_variables
            )
            
            if not messages:
                self.logger.warning(f"任务没有消息可发送: {task.config.name}")
                return
                
            # 发送消息到所有目标聊天
            success_count = 0
            total_count = 0
            
            for chat_id in task.config.target_chats:
                for message in messages:
                    total_count += 1
                    
                    try:
                        success = await self._send_message(chat_id, message)
                        if success:
                            success_count += 1
                            
                    except Exception as e:
                        self.logger.error(f"发送消息失败: {e}")
                        
            task.last_run = datetime.now()
            
            self.logger.info(
                f"任务执行完成: {task.config.name} - "
                f"成功: {success_count}/{total_count}"
            )
            
        except Exception as e:
            task.error_count += 1
            task.last_error = str(e)
            self.logger.error(f"任务执行异常: {task.config.name} - {e}")
            
        finally:
            task.is_running = False
            
            # 更新下次运行时间
            job = self.scheduler.get_job(task_id)
            if job and job.next_run_time:
                task.next_run = job.next_run_time.replace(tzinfo=None)
                
    async def _send_message(self, chat_id: str, message: Dict[str, Any]) -> bool:
        """
        发送单条消息
        
        Args:
            chat_id: 聊天ID
            message: 消息内容
            
        Returns:
            是否发送成功
        """
        try:
            message_type = message.get('type', 'text')
            
            if message_type == 'text':
                return await self.sender.send_text_message(
                    chat_id=chat_id,
                    text=message['content'],
                    parse_mode=message.get('parse_mode'),
                    reply_to_message_id=message.get('reply_to_message_id')
                )
                
            elif message_type == 'photo':
                if message.get('file_path'):
                    return await self.sender.send_photo_message(
                        chat_id=chat_id,
                        photo_path=message['file_path'],
                        caption=message.get('content', ''),
                        parse_mode=message.get('parse_mode'),
                        reply_to_message_id=message.get('reply_to_message_id')
                    )
                    
            elif message_type == 'document':
                if message.get('file_path'):
                    return await self.sender.send_document_message(
                        chat_id=chat_id,
                        document_path=message['file_path'],
                        caption=message.get('content', ''),
                        parse_mode=message.get('parse_mode'),
                        reply_to_message_id=message.get('reply_to_message_id')
                    )
                    
            elif message_type == 'video':
                if message.get('file_path'):
                    return await self.sender.send_video_message(
                        chat_id=chat_id,
                        video_path=message['file_path'],
                        caption=message.get('content', ''),
                        parse_mode=message.get('parse_mode'),
                        reply_to_message_id=message.get('reply_to_message_id')
                    )
                    
            else:
                self.logger.warning(f"不支持的消息类型: {message_type}")
                return False
                
        except Exception as e:
            self.logger.error(f"发送消息异常: {e}")
            return False
            
        return False
        
    def _job_listener(self, event: JobExecutionEvent) -> None:
        """任务执行事件监听器"""
        job_id = event.job_id
        
        if job_id in self.tasks:
            task = self.tasks[job_id]
            
            if event.exception:
                task.error_count += 1
                task.last_error = str(event.exception)
                self.logger.error(f"任务执行出错: {task.config.name} - {event.exception}")
            else:
                self.logger.debug(f"任务执行成功: {task.config.name}")
                
    def get_task_status(self, task_id: str) -> Optional[Dict[str, Any]]:
        """
        获取任务状态
        
        Args:
            task_id: 任务ID
            
        Returns:
            任务状态字典
        """
        if task_id not in self.tasks:
            return None
            
        task = self.tasks[task_id]
        
        return {
            'id': task.id,
            'name': task.config.name,
            'description': task.config.description,
            'enabled': task.config.enabled,
            'is_running': task.is_running,
            'run_count': task.run_count,
            'error_count': task.error_count,
            'last_run': task.last_run.isoformat() if task.last_run else None,
            'next_run': task.next_run.isoformat() if task.next_run else None,
            'last_error': task.last_error,
            'cron': task.config.cron,
            'interval': task.config.interval
        }
        
    def get_all_tasks_status(self) -> List[Dict[str, Any]]:
        """获取所有任务状态"""
        return [
            self.get_task_status(task_id) 
            for task_id in self.tasks.keys()
        ]
        
    def get_scheduler_status(self) -> Dict[str, Any]:
        """获取调度器状态"""
        return {
            'is_running': self._is_running,
            'timezone': self.config.timezone,
            'max_workers': self.config.max_workers,
            'total_tasks': len(self.tasks),
            'enabled_tasks': len([t for t in self.tasks.values() if t.config.enabled]),
            'running_tasks': len([t for t in self.tasks.values() if t.is_running])
        }