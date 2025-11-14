"""
速率限制器 - 控制API调用频率
"""
import asyncio
import time
from typing import Dict, Optional
from collections import defaultdict, deque
import logging


class TokenBucket:
    """令牌桶算法实现"""
    
    def __init__(self, capacity: int, refill_rate: float):
        """
        初始化令牌桶
        
        Args:
            capacity: 桶容量
            refill_rate: 每秒填充的令牌数
        """
        self.capacity = capacity
        self.tokens = capacity
        self.refill_rate = refill_rate
        self.last_refill = time.time()
        self._lock = asyncio.Lock()
        
    async def acquire(self, tokens: int = 1) -> None:
        """
        获取令牌
        
        Args:
            tokens: 需要的令牌数
        """
        async with self._lock:
            await self._refill()
            
            # 如果令牌不足，等待
            while self.tokens < tokens:
                wait_time = (tokens - self.tokens) / self.refill_rate
                await asyncio.sleep(wait_time)
                await self._refill()
                
            self.tokens -= tokens
            
    async def _refill(self) -> None:
        """填充令牌"""
        now = time.time()
        time_passed = now - self.last_refill
        tokens_to_add = time_passed * self.refill_rate
        
        self.tokens = min(self.capacity, self.tokens + tokens_to_add)
        self.last_refill = now


class RateLimiter:
    """
    速率限制器
    
    实现Telegram API的速率限制:
    - 全局: 30条消息/秒
    - 每个群组: 20条消息/分钟
    """
    
    def __init__(self, 
                 global_rate: float = 30.0, 
                 chat_rate: float = 20.0/60.0,
                 burst_size: int = 10):
        """
        初始化速率限制器
        
        Args:
            global_rate: 全局速率 (消息/秒)
            chat_rate: 每个聊天的速率 (消息/秒)
            burst_size: 突发容量
        """
        self.global_bucket = TokenBucket(burst_size, global_rate)
        self.chat_buckets: Dict[int, TokenBucket] = {}
        self.chat_rate = chat_rate
        self.burst_size = burst_size
        
        # 清理过期桶的任务
        self._cleanup_task: Optional[asyncio.Task] = None
        self._last_cleanup = time.time()
        self._cleanup_interval = 300  # 5分钟清理一次
        
        self.logger = logging.getLogger(__name__)
        
    async def acquire(self, chat_id: Optional[int] = None) -> None:
        """
        获取发送权限
        
        Args:
            chat_id: 聊天ID，None表示只检查全局限制
        """
        # 全局限制
        await self.global_bucket.acquire()
        
        # 聊天限制
        if chat_id is not None:
            chat_bucket = await self._get_chat_bucket(chat_id)
            await chat_bucket.acquire()
            
        # 定期清理
        await self._maybe_cleanup()
        
    async def _get_chat_bucket(self, chat_id: int) -> TokenBucket:
        """获取聊天的令牌桶"""
        if chat_id not in self.chat_buckets:
            self.chat_buckets[chat_id] = TokenBucket(
                self.burst_size, 
                self.chat_rate
            )
        return self.chat_buckets[chat_id]
        
    async def _maybe_cleanup(self) -> None:
        """可能执行清理任务"""
        now = time.time()
        if now - self._last_cleanup > self._cleanup_interval:
            await self._cleanup_old_buckets()
            self._last_cleanup = now
            
    async def _cleanup_old_buckets(self) -> None:
        """清理长时间未使用的令牌桶"""
        now = time.time()
        to_remove = []
        
        for chat_id, bucket in self.chat_buckets.items():
            # 如果超过1小时未使用，则删除
            if now - bucket.last_refill > 3600:
                to_remove.append(chat_id)
                
        for chat_id in to_remove:
            del self.chat_buckets[chat_id]
            
        if to_remove:
            self.logger.debug(f"清理了 {len(to_remove)} 个过期的聊天令牌桶")
            
    def get_status(self) -> Dict:
        """获取速率限制器状态"""
        return {
            'global_tokens': self.global_bucket.tokens,
            'global_capacity': self.global_bucket.capacity,
            'active_chats': len(self.chat_buckets),
            'cleanup_interval': self._cleanup_interval
        }
        
    async def reset(self) -> None:
        """重置所有限制器"""
        self.global_bucket.tokens = self.global_bucket.capacity
        self.chat_buckets.clear()
        self.logger.info("速率限制器已重置")


# 全局速率限制器实例
_global_rate_limiter: Optional[RateLimiter] = None


def get_rate_limiter() -> RateLimiter:
    """获取全局速率限制器实例"""
    global _global_rate_limiter
    if _global_rate_limiter is None:
        _global_rate_limiter = RateLimiter()
    return _global_rate_limiter


def set_rate_limiter(limiter: RateLimiter) -> None:
    """设置全局速率限制器实例"""
    global _global_rate_limiter
    _global_rate_limiter = limiter