"""
Cron调度器 - 基于APScheduler的定时任务调度器
"""
import asyncio
import logging
from typing import Dict, List, Optional, Callable, Any, Union
from datetime import datetime, timezone, timedelta
import pytz
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.events import EVENT_JOB_EXECUTED, EVENT_JOB_ERROR, JobExecutionEvent
from apscheduler.job import Job

from ..config.config_manager import SchedulerConfig, ScheduleRule
from .task_manager import TaskManager


class CronScheduler:
    """
    Cron调度器
    
    功能:
    - 支持Cron表达式和固定间隔调度
    - 时区处理
    - 任务状态监控
    - 动态添加/移除任务
    """
    
    def __init__(self, 
                 scheduler_config: SchedulerConfig,
                 task_manager: TaskManager):
        """
        初始化Cron调度器
        
        Args:
            scheduler_config: 调度器配置
            task_manager: 任务管理器
        """
        self.config = scheduler_config
        self.task_manager = task_manager
        
        # 初始化APScheduler
        self.scheduler = AsyncIOScheduler(
            timezone=scheduler_config.timezone,
            max_workers=scheduler_config.max_workers
        )
        
        # 调度任务注册表
        self._scheduled_jobs: Dict[str, Job] = {}
        
        # 事件监听
        self.scheduler.add_listener(
            self._job_executed_listener,
            EVENT_JOB_EXECUTED | EVENT_JOB_ERROR
        )
        
        self.logger = logging.getLogger(__name__)
        
    async def start(self) -> None:
        """启动调度器"""
        if not self.config.enabled:
            self.logger.info("调度器已禁用，跳过启动")
            return
            
        if self.scheduler.running:
            self.logger.warning("调度器已在运行")
            return
            
        try:
            self.scheduler.start()
            self.logger.info(f"调度器已启动，时区: {self.config.timezone}")
        except Exception as e:
            self.logger.error(f"调度器启动失败: {e}")
            raise
            
    async def shutdown(self, wait: bool = True) -> None:
        """关闭调度器"""
        if not self.scheduler.running:
            return
            
        try:
            self.scheduler.shutdown(wait=wait)
            self._scheduled_jobs.clear()
            self.logger.info("调度器已关闭")
        except Exception as e:
            self.logger.error(f"调度器关闭失败: {e}")
            
    def add_job(self, 
                task_name: str, 
                schedule_rule: ScheduleRule,
                replace_existing: bool = True) -> bool:
        """
        添加定时任务
        
        Args:
            task_name: 任务名称
            schedule_rule: 调度规则
            replace_existing: 是否替换已存在的任务
            
        Returns:
            是否成功添加
        """
        try:
            if not schedule_rule.enabled:
                self.logger.info(f"调度规则已禁用: {task_name}")
                return False
                
            # 移除已存在的任务
            if task_name in self._scheduled_jobs:
                if replace_existing:
                    self.remove_job(task_name)
                else:
                    self.logger.warning(f"任务已存在且不允许替换: {task_name}")
                    return False
                    
            # 创建触发器
            trigger = self._create_trigger(schedule_rule)
            if not trigger:
                self.logger.error(f"无法创建触发器: {task_name}")
                return False
                
            # 添加任务到调度器
            job = self.scheduler.add_job(
                func=self._execute_task_wrapper,
                trigger=trigger,
                args=[task_name],
                id=f"task_{task_name}",
                name=f"Task: {task_name}",
                replace_existing=replace_existing,
                max_instances=1,  # 防止任务重叠执行
                coalesce=True,    # 合并延迟的任务
                misfire_grace_time=60  # 错过执行的容错时间
            )
            
            self._scheduled_jobs[task_name] = job
            self.logger.info(f"已添加定时任务: {task_name}")
            return True
            
        except Exception as e:
            self.logger.error(f"添加定时任务失败: {task_name}, 错误: {e}")
            return False
            
    def remove_job(self, task_name: str) -> bool:
        """
        移除定时任务
        
        Args:
            task_name: 任务名称
            
        Returns:
            是否成功移除
        """
        try:
            job_id = f"task_{task_name}"
            
            if self.scheduler.get_job(job_id):
                self.scheduler.remove_job(job_id)
                
            if task_name in self._scheduled_jobs:
                del self._scheduled_jobs[task_name]
                
            self.logger.info(f"已移除定时任务: {task_name}")
            return True
            
        except Exception as e:
            self.logger.error(f"移除定时任务失败: {task_name}, 错误: {e}")
            return False
            
    def pause_job(self, task_name: str) -> bool:
        """暂停任务"""
        try:
            job_id = f"task_{task_name}"
            job = self.scheduler.get_job(job_id)
            
            if job:
                job.pause()
                self.logger.info(f"已暂停任务: {task_name}")
                return True
                
            return False
            
        except Exception as e:
            self.logger.error(f"暂停任务失败: {task_name}, 错误: {e}")
            return False
            
    def resume_job(self, task_name: str) -> bool:
        """恢复任务"""
        try:
            job_id = f"task_{task_name}"
            job = self.scheduler.get_job(job_id)
            
            if job:
                job.resume()
                self.logger.info(f"已恢复任务: {task_name}")
                return True
                
            return False
            
        except Exception as e:
            self.logger.error(f"恢复任务失败: {task_name}, 错误: {e}")
            return False
            
    def get_job_info(self, task_name: str) -> Optional[Dict[str, Any]]:
        """获取任务信息"""
        try:
            job_id = f"task_{task_name}"
            job = self.scheduler.get_job(job_id)
            
            if not job:
                return None
                
            return {
                'id': job.id,
                'name': job.name,
                'next_run_time': job.next_run_time.isoformat() if job.next_run_time else None,
                'trigger': str(job.trigger),
                'coalesce': job.coalesce,
                'max_instances': job.max_instances,
                'misfire_grace_time': job.misfire_grace_time,
                'executor': job.executor,
                'pending': job.pending
            }
            
        except Exception as e:
            self.logger.error(f"获取任务信息失败: {task_name}, 错误: {e}")
            return None
            
    def get_all_jobs(self) -> List[Dict[str, Any]]:
        """获取所有任务信息"""
        jobs_info = []
        
        for job in self.scheduler.get_jobs():
            if job.id.startswith('task_'):
                task_name = job.id[5:]  # 移除 'task_' 前缀
                job_info = self.get_job_info(task_name)
                if job_info:
                    job_info['task_name'] = task_name
                    jobs_info.append(job_info)
                    
        return jobs_info
        
    def _create_trigger(self, schedule_rule: ScheduleRule):
        """根据调度规则创建触发器"""
        try:
            # 获取时区对象
            tz = pytz.timezone(self.config.timezone)
            
            # Cron表达式触发器
            if schedule_rule.cron:
                return self._create_cron_trigger(schedule_rule.cron, tz)
                
            # 间隔时间触发器
            elif schedule_rule.interval:
                return self._create_interval_trigger(schedule_rule.interval, tz)
                
            else:
                raise ValueError("必须指定cron表达式或间隔时间")
                
        except Exception as e:
            self.logger.error(f"创建触发器失败: {e}")
            return None
            
    def _create_cron_trigger(self, cron_expression: str, timezone):
        """创建Cron触发器"""
        try:
            # 解析cron表达式
            # 支持标准的 5 字段或 6 字段格式
            fields = cron_expression.strip().split()
            
            if len(fields) == 5:
                # 标准5字段: 分 时 日 月 周
                minute, hour, day, month, day_of_week = fields
                return CronTrigger(
                    minute=minute,
                    hour=hour,
                    day=day,
                    month=month,
                    day_of_week=day_of_week,
                    timezone=timezone
                )
            elif len(fields) == 6:
                # 6字段格式: 秒 分 时 日 月 周
                second, minute, hour, day, month, day_of_week = fields
                return CronTrigger(
                    second=second,
                    minute=minute,
                    hour=hour,
                    day=day,
                    month=month,
                    day_of_week=day_of_week,
                    timezone=timezone
                )
            else:
                raise ValueError(f"不支持的cron表达式格式: {cron_expression}")
                
        except Exception as e:
            self.logger.error(f"创建Cron触发器失败: {cron_expression}, 错误: {e}")
            return None
            
    def _create_interval_trigger(self, interval_seconds: int, timezone):
        """创建间隔触发器"""
        try:
            if interval_seconds <= 0:
                raise ValueError("间隔时间必须大于0")
                
            return IntervalTrigger(
                seconds=interval_seconds,
                timezone=timezone
            )
            
        except Exception as e:
            self.logger.error(f"创建间隔触发器失败: {interval_seconds}, 错误: {e}")
            return None
            
    async def _execute_task_wrapper(self, task_name: str) -> None:
        """任务执行包装器"""
        try:
            self.logger.debug(f"调度器触发任务执行: {task_name}")
            await self.task_manager.execute_task(task_name)
        except Exception as e:
            self.logger.error(f"调度任务执行异常: {task_name}, 错误: {e}")
            
    def _job_executed_listener(self, event: JobExecutionEvent) -> None:
        """任务执行事件监听器"""
        job_id = event.job_id
        
        if job_id.startswith('task_'):
            task_name = job_id[5:]
            
            if event.exception:
                self.logger.error(f"调度任务执行失败: {task_name}, 异常: {event.exception}")
            else:
                self.logger.debug(f"调度任务执行完成: {task_name}")
                
    def validate_cron_expression(self, cron_expression: str) -> Dict[str, Any]:
        """
        验证Cron表达式
        
        Args:
            cron_expression: Cron表达式
            
        Returns:
            验证结果
        """
        result = {
            'valid': False,
            'error': None,
            'next_runs': []
        }
        
        try:
            tz = pytz.timezone(self.config.timezone)
            trigger = self._create_cron_trigger(cron_expression, tz)
            
            if trigger:
                # 计算未来几次执行时间
                now = datetime.now(tz)
                next_runs = []
                
                for i in range(5):  # 获取未来5次执行时间
                    next_run = trigger.get_next_fire_time(now, now)
                    if next_run:
                        next_runs.append(next_run.isoformat())
                        now = next_run + timedelta(seconds=1)
                    else:
                        break
                        
                result['valid'] = True
                result['next_runs'] = next_runs
                
        except Exception as e:
            result['error'] = str(e)
            
        return result
        
    def get_scheduler_stats(self) -> Dict[str, Any]:
        """获取调度器统计信息"""
        return {
            'running': self.scheduler.running,
            'timezone': str(self.scheduler.timezone),
            'max_workers': self.config.max_workers,
            'total_jobs': len(self.scheduler.get_jobs()),
            'scheduled_tasks': len(self._scheduled_jobs),
            'executor_info': {
                name: {
                    'class': executor.__class__.__name__,
                    'max_workers': getattr(executor, '_max_workers', 'N/A')
                }
                for name, executor in self.scheduler._executors.items()
            }
        }