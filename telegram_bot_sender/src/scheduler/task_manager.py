"""
任务管理器 - 负责管理和执行定时任务
"""
import asyncio
import logging
from typing import Dict, List, Optional, Callable, Any
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import uuid
import threading

from ..config.config_manager import TaskConfig
from ..message.processor import MessageProcessor
from ..message.queue import MessageQueue, QueuedMessage


class TaskStatus(Enum):
    """任务状态"""
    IDLE = "idle"           # 空闲等待
    RUNNING = "running"     # 正在执行
    COMPLETED = "completed" # 执行完成
    FAILED = "failed"       # 执行失败
    DISABLED = "disabled"   # 已禁用


@dataclass
class TaskExecution:
    """任务执行记录"""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    task_name: str = ""
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    status: TaskStatus = TaskStatus.IDLE
    error_message: Optional[str] = None
    messages_sent: int = 0
    messages_failed: int = 0


class TaskManager:
    """
    任务管理器
    
    功能:
    - 管理定时任务的执行
    - 任务状态跟踪
    - 执行历史记录
    - 任务依赖管理
    """
    
    def __init__(self, 
                 message_processor: MessageProcessor,
                 message_queue: MessageQueue):
        """
        初始化任务管理器
        
        Args:
            message_processor: 消息处理器
            message_queue: 消息队列
        """
        self.message_processor = message_processor
        self.message_queue = message_queue
        
        # 任务注册表
        self._tasks: Dict[str, TaskConfig] = {}
        self._task_executions: List[TaskExecution] = []
        
        # 执行控制
        self._running_tasks: Dict[str, asyncio.Task] = {}
        self._lock = threading.RLock()
        
        # 回调函数
        self._task_callbacks: Dict[str, List[Callable]] = {
            'before_execute': [],
            'after_execute': [],
            'on_success': [],
            'on_failure': []
        }
        
        self.logger = logging.getLogger(__name__)
        
    def register_task(self, task_config: TaskConfig) -> None:
        """
        注册任务
        
        Args:
            task_config: 任务配置
        """
        with self._lock:
            self._tasks[task_config.name] = task_config
            self.logger.info(f"已注册任务: {task_config.name}")
            
    def unregister_task(self, task_name: str) -> bool:
        """
        注销任务
        
        Args:
            task_name: 任务名称
            
        Returns:
            是否成功注销
        """
        with self._lock:
            if task_name in self._tasks:
                # 如果任务正在运行，先停止
                if task_name in self._running_tasks:
                    self._running_tasks[task_name].cancel()
                    del self._running_tasks[task_name]
                    
                del self._tasks[task_name]
                self.logger.info(f"已注销任务: {task_name}")
                return True
            return False
            
    def get_task(self, task_name: str) -> Optional[TaskConfig]:
        """获取任务配置"""
        return self._tasks.get(task_name)
        
    def get_all_tasks(self) -> Dict[str, TaskConfig]:
        """获取所有任务配置"""
        return self._tasks.copy()
        
    def is_task_running(self, task_name: str) -> bool:
        """检查任务是否正在运行"""
        return task_name in self._running_tasks
        
    async def execute_task(self, task_name: str, force: bool = False) -> TaskExecution:
        """
        执行指定任务
        
        Args:
            task_name: 任务名称
            force: 强制执行（忽略正在运行的检查）
            
        Returns:
            任务执行记录
        """
        with self._lock:
            # 检查任务是否存在
            if task_name not in self._tasks:
                raise ValueError(f"任务不存在: {task_name}")
                
            task_config = self._tasks[task_name]
            
            # 检查任务是否启用
            if not task_config.enabled:
                raise ValueError(f"任务已禁用: {task_name}")
                
            # 检查是否已在运行
            if not force and task_name in self._running_tasks:
                raise ValueError(f"任务正在运行: {task_name}")
                
        # 创建执行记录
        execution = TaskExecution(
            task_name=task_name,
            started_at=datetime.now(),
            status=TaskStatus.RUNNING
        )
        
        # 添加到执行历史
        self._task_executions.append(execution)
        
        try:
            # 执行前回调
            await self._call_callbacks('before_execute', task_config, execution)
            
            # 创建并启动任务
            task = asyncio.create_task(self._execute_task_internal(task_config, execution))
            self._running_tasks[task_name] = task
            
            # 等待任务完成
            await task
            
        except asyncio.CancelledError:
            execution.status = TaskStatus.FAILED
            execution.error_message = "任务被取消"
            self.logger.warning(f"任务被取消: {task_name}")
        except Exception as e:
            execution.status = TaskStatus.FAILED
            execution.error_message = str(e)
            self.logger.error(f"任务执行失败: {task_name}, 错误: {e}")
        finally:
            # 清理运行状态
            if task_name in self._running_tasks:
                del self._running_tasks[task_name]
                
            execution.completed_at = datetime.now()
            
            # 执行后回调
            try:
                await self._call_callbacks('after_execute', task_config, execution)
                
                if execution.status == TaskStatus.COMPLETED:
                    await self._call_callbacks('on_success', task_config, execution)
                else:
                    await self._call_callbacks('on_failure', task_config, execution)
            except Exception as e:
                self.logger.error(f"执行回调函数异常: {e}")
                
        return execution
        
    async def _execute_task_internal(self, task_config: TaskConfig, execution: TaskExecution) -> None:
        """内部任务执行逻辑"""
        try:
            self.logger.info(f"开始执行任务: {task_config.name}")
            
            # 处理消息文件
            if not task_config.message or not task_config.message.source_file:
                raise ValueError("任务缺少消息配置")
                
            messages = await self.message_processor.process_message_file(
                file_path=task_config.message.source_file,
                message_type=task_config.message.message_type or "auto",
                template_variables=task_config.message.template_variables or {}
            )
            
            if not messages:
                self.logger.warning(f"任务 {task_config.name} 没有生成任何消息")
                execution.status = TaskStatus.COMPLETED
                return
                
            # 确定目标群组
            target_chats = task_config.target_chats or []
            if not target_chats:
                raise ValueError("任务缺少目标群组配置")
                
            # 创建队列消息
            queued_messages = []
            for message in messages:
                for chat_id in target_chats:
                    queued_msg = QueuedMessage(
                        chat_id=int(chat_id),
                        content=message.content,
                        message_type=message.message_type,
                        file_path=message.file_path,
                        parse_mode=message.parse_mode,
                        task_name=task_config.name,
                        priority=1  # 定时任务使用高优先级
                    )
                    queued_messages.append(queued_msg)
                    
            # 添加到消息队列
            for queued_msg in queued_messages:
                await self.message_queue.add_message(queued_msg)
                
            execution.messages_sent = len(queued_messages)
            execution.status = TaskStatus.COMPLETED
            
            self.logger.info(f"任务 {task_config.name} 执行完成，生成 {len(queued_messages)} 条消息")
            
        except Exception as e:
            execution.status = TaskStatus.FAILED
            execution.error_message = str(e)
            raise
            
    async def stop_task(self, task_name: str) -> bool:
        """
        停止指定任务
        
        Args:
            task_name: 任务名称
            
        Returns:
            是否成功停止
        """
        with self._lock:
            if task_name in self._running_tasks:
                task = self._running_tasks[task_name]
                task.cancel()
                
                try:
                    await asyncio.wait_for(task, timeout=5.0)
                except (asyncio.CancelledError, asyncio.TimeoutError):
                    pass
                    
                self.logger.info(f"已停止任务: {task_name}")
                return True
                
        return False
        
    async def stop_all_tasks(self) -> int:
        """
        停止所有正在运行的任务
        
        Returns:
            停止的任务数量
        """
        with self._lock:
            tasks = list(self._running_tasks.items())
            
        stopped_count = 0
        for task_name, task in tasks:
            if await self.stop_task(task_name):
                stopped_count += 1
                
        return stopped_count
        
    def add_callback(self, event: str, callback: Callable) -> None:
        """
        添加任务事件回调
        
        Args:
            event: 事件类型 (before_execute, after_execute, on_success, on_failure)
            callback: 回调函数
        """
        if event in self._task_callbacks:
            self._task_callbacks[event].append(callback)
        else:
            raise ValueError(f"不支持的事件类型: {event}")
            
    def remove_callback(self, event: str, callback: Callable) -> bool:
        """
        移除任务事件回调
        
        Args:
            event: 事件类型
            callback: 回调函数
            
        Returns:
            是否成功移除
        """
        if event in self._task_callbacks and callback in self._task_callbacks[event]:
            self._task_callbacks[event].remove(callback)
            return True
        return False
        
    async def _call_callbacks(self, event: str, task_config: TaskConfig, execution: TaskExecution) -> None:
        """调用事件回调函数"""
        for callback in self._task_callbacks.get(event, []):
            try:
                if asyncio.iscoroutinefunction(callback):
                    await callback(task_config, execution)
                else:
                    callback(task_config, execution)
            except Exception as e:
                self.logger.error(f"回调函数执行异常: {event}, {e}")
                
    def get_task_status(self) -> Dict[str, Any]:
        """获取任务状态概览"""
        with self._lock:
            running_tasks = list(self._running_tasks.keys())
            
        total_tasks = len(self._tasks)
        enabled_tasks = sum(1 for task in self._tasks.values() if task.enabled)
        
        return {
            'total_tasks': total_tasks,
            'enabled_tasks': enabled_tasks,
            'running_tasks': len(running_tasks),
            'running_task_names': running_tasks
        }
        
    def get_execution_history(self, task_name: Optional[str] = None, limit: int = 50) -> List[TaskExecution]:
        """
        获取任务执行历史
        
        Args:
            task_name: 可选的任务名称过滤
            limit: 返回记录数量限制
            
        Returns:
            执行记录列表
        """
        executions = self._task_executions
        
        if task_name:
            executions = [e for e in executions if e.task_name == task_name]
            
        # 按时间倒序排列
        executions.sort(key=lambda x: x.started_at or datetime.min, reverse=True)
        
        return executions[:limit]
        
    def clear_execution_history(self, task_name: Optional[str] = None) -> int:
        """
        清空执行历史
        
        Args:
            task_name: 可选的任务名称过滤
            
        Returns:
            清除的记录数量
        """
        if task_name:
            before_count = len(self._task_executions)
            self._task_executions = [e for e in self._task_executions if e.task_name != task_name]
            cleared = before_count - len(self._task_executions)
        else:
            cleared = len(self._task_executions)
            self._task_executions.clear()
            
        self.logger.info(f"已清除 {cleared} 条执行记录")
        return cleared