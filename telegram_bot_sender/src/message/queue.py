"""
消息队列管理 - 负责消息的排队发送和频率控制
"""
import asyncio
import time
from typing import List, Dict, Any, Optional, Callable, Tuple
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
import threading
import uuid
from collections import deque
import logging


class MessageStatus(Enum):
    """消息状态"""
    PENDING = "pending"      # 等待发送
    SENDING = "sending"      # 正在发送
    SENT = "sent"           # 发送成功
    FAILED = "failed"       # 发送失败
    RETRY = "retry"         # 等待重试


@dataclass
class QueuedMessage:
    """队列中的消息"""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    chat_id: int = 0
    content: str = ""
    message_type: str = "text"
    file_path: Optional[str] = None
    reply_to_message_id: Optional[int] = None
    parse_mode: Optional[str] = None
    
    # 元数据
    task_name: str = ""
    priority: int = 5  # 1-10, 数字越小优先级越高
    created_at: datetime = field(default_factory=datetime.now)
    scheduled_at: Optional[datetime] = None
    
    # 状态信息
    status: MessageStatus = MessageStatus.PENDING
    attempts: int = 0
    max_attempts: int = 3
    last_error: Optional[str] = None
    sent_at: Optional[datetime] = None


class MessageQueue:
    """
    消息队列管理器
    
    功能:
    - 消息排队和优先级管理
    - 发送频率控制
    - 重试机制
    - 发送统计
    """
    
    def __init__(self, max_messages_per_second: float = 0.2, max_queue_size: int = 1000):
        """
        初始化消息队列
        
        Args:
            max_messages_per_second: 每秒最大发送消息数
            max_queue_size: 队列最大容量
        """
        self.max_messages_per_second = max_messages_per_second
        self.max_queue_size = max_queue_size
        self.min_interval = 1.0 / max_messages_per_second if max_messages_per_second > 0 else 0
        
        # 消息队列 (优先级队列)
        self._queue: List[QueuedMessage] = []
        self._lock = threading.RLock()
        
        # 发送控制
        self._last_send_time = 0
        self._is_running = False
        self._worker_task: Optional[asyncio.Task] = None
        
        # 统计信息
        self._stats = {
            'total_queued': 0,
            'total_sent': 0,
            'total_failed': 0,
            'last_reset': datetime.now()
        }
        
        # 回调函数
        self._send_callback: Optional[Callable] = None
        self._status_callback: Optional[Callable] = None
        
        self.logger = logging.getLogger(__name__)
        
    def set_send_callback(self, callback: Callable) -> None:
        """
        设置消息发送回调函数
        
        Args:
            callback: 异步回调函数 (message: QueuedMessage) -> bool
        """
        self._send_callback = callback
        
    def set_status_callback(self, callback: Callable) -> None:
        """
        设置状态变更回调函数
        
        Args:
            callback: 回调函数 (message: QueuedMessage, old_status: MessageStatus)
        """
        self._status_callback = callback
        
    async def add_message(self, message: QueuedMessage) -> str:
        """
        添加消息到队列
        
        Args:
            message: 消息对象
            
        Returns:
            消息ID
        """
        with self._lock:
            # 检查队列容量
            if len(self._queue) >= self.max_queue_size:
                raise RuntimeError(f"消息队列已满 (最大: {self.max_queue_size})")
                
            # 插入到正确位置（按优先级排序）
            inserted = False
            for i, existing in enumerate(self._queue):
                if message.priority < existing.priority:
                    self._queue.insert(i, message)
                    inserted = True
                    break
                    
            if not inserted:
                self._queue.append(message)
                
            self._stats['total_queued'] += 1
            
            self.logger.debug(f"消息已加入队列: {message.id}, 优先级: {message.priority}")
            return message.id
            
    async def start_worker(self) -> None:
        """启动消息发送工作线程"""
        if self._is_running:
            return
            
        self._is_running = True
        self._worker_task = asyncio.create_task(self._worker_loop())
        self.logger.info("消息队列工作线程已启动")
        
    async def stop_worker(self) -> None:
        """停止消息发送工作线程"""
        self._is_running = False
        
        if self._worker_task:
            try:
                await asyncio.wait_for(self._worker_task, timeout=5.0)
            except asyncio.TimeoutError:
                self._worker_task.cancel()
                
        self.logger.info("消息队列工作线程已停止")
        
    async def _worker_loop(self) -> None:
        """工作线程主循环"""
        while self._is_running:
            try:
                message = await self._get_next_message()
                
                if message:
                    await self._process_message(message)
                else:
                    # 队列为空，等待一段时间
                    await asyncio.sleep(0.1)
                    
            except Exception as e:
                self.logger.error(f"消息队列工作线程异常: {e}")
                await asyncio.sleep(1)
                
    async def _get_next_message(self) -> Optional[QueuedMessage]:
        """获取下一个要发送的消息"""
        with self._lock:
            if not self._queue:
                return None
                
            now = datetime.now()
            
            # 查找可以发送的消息
            for i, message in enumerate(self._queue):
                # 检查是否到了预定时间
                if message.scheduled_at and message.scheduled_at > now:
                    continue
                    
                # 检查发送间隔
                if self._should_wait_for_rate_limit():
                    return None
                    
                # 移除并返回消息
                return self._queue.pop(i)
                
            return None
            
    def _should_wait_for_rate_limit(self) -> bool:
        """检查是否需要等待发送频率限制"""
        if self.min_interval <= 0:
            return False
            
        current_time = time.time()
        elapsed = current_time - self._last_send_time
        return elapsed < self.min_interval
        
    async def _process_message(self, message: QueuedMessage) -> None:
        """处理单个消息的发送"""
        try:
            # 更新状态
            old_status = message.status
            message.status = MessageStatus.SENDING
            self._notify_status_change(message, old_status)
            
            # 执行发送
            if self._send_callback:
                success = await self._send_callback(message)
            else:
                # 没有发送回调，直接标记为成功（测试模式）
                await asyncio.sleep(0.1)
                success = True
                
            # 更新发送时间和统计
            self._last_send_time = time.time()
            
            if success:
                message.status = MessageStatus.SENT
                message.sent_at = datetime.now()
                self._stats['total_sent'] += 1
                self.logger.debug(f"消息发送成功: {message.id}")
            else:
                await self._handle_send_failure(message, "发送回调返回失败")
                
            self._notify_status_change(message, MessageStatus.SENDING)
            
        except Exception as e:
            await self._handle_send_failure(message, str(e))
            
    async def _handle_send_failure(self, message: QueuedMessage, error: str) -> None:
        """处理发送失败"""
        message.attempts += 1
        message.last_error = error
        
        if message.attempts < message.max_attempts:
            # 重试
            message.status = MessageStatus.RETRY
            
            # 计算退避延迟 (指数退避)
            delay = min(60, 2 ** message.attempts)
            message.scheduled_at = datetime.now() + timedelta(seconds=delay)
            
            # 重新加入队列
            with self._lock:
                self._queue.append(message)
                self._queue.sort(key=lambda x: x.priority)
                
            self.logger.warning(f"消息发送失败，将在 {delay}s 后重试: {message.id}, 错误: {error}")
        else:
            # 重试次数用完，标记为失败
            message.status = MessageStatus.FAILED
            self._stats['total_failed'] += 1
            self.logger.error(f"消息发送彻底失败: {message.id}, 错误: {error}")
            
    def _notify_status_change(self, message: QueuedMessage, old_status: MessageStatus) -> None:
        """通知状态变更"""
        if self._status_callback and message.status != old_status:
            try:
                self._status_callback(message, old_status)
            except Exception as e:
                self.logger.error(f"状态回调异常: {e}")
                
    def get_queue_status(self) -> Dict[str, Any]:
        """获取队列状态"""
        with self._lock:
            status_counts = {}
            for message in self._queue:
                status = message.status.value
                status_counts[status] = status_counts.get(status, 0) + 1
                
            return {
                'queue_size': len(self._queue),
                'max_queue_size': self.max_queue_size,
                'is_running': self._is_running,
                'messages_per_second': self.max_messages_per_second,
                'status_counts': status_counts,
                'statistics': self._stats.copy()
            }
            
    def get_pending_messages(self, limit: int = 50) -> List[QueuedMessage]:
        """获取等待发送的消息列表"""
        with self._lock:
            return [msg for msg in self._queue if msg.status == MessageStatus.PENDING][:limit]
            
    def remove_message(self, message_id: str) -> bool:
        """
        从队列中移除消息
        
        Args:
            message_id: 消息ID
            
        Returns:
            是否成功移除
        """
        with self._lock:
            for i, message in enumerate(self._queue):
                if message.id == message_id:
                    self._queue.pop(i)
                    self.logger.debug(f"消息已从队列移除: {message_id}")
                    return True
            return False
            
    def clear_queue(self) -> int:
        """
        清空消息队列
        
        Returns:
            清除的消息数量
        """
        with self._lock:
            count = len(self._queue)
            self._queue.clear()
            self.logger.info(f"已清空消息队列，移除 {count} 条消息")
            return count
            
    def reset_statistics(self) -> None:
        """重置统计信息"""
        self._stats = {
            'total_queued': 0,
            'total_sent': 0,
            'total_failed': 0,
            'last_reset': datetime.now()
        }
        self.logger.info("消息队列统计信息已重置")