"""
Telegram Bot发送器 - 负责实际的消息发送
"""
import asyncio
import logging
from typing import Dict, List, Optional, Any, Union
from pathlib import Path
import aiofiles
import mimetypes
from datetime import datetime

from telegram import Bot as TelegramBot, InputMediaPhoto, InputMediaDocument, InputMediaVideo, InputMediaAudio
from telegram.error import TelegramError, RetryAfter, BadRequest, Forbidden
from telegram.constants import ParseMode

from src.rate_limiter import RateLimiter
from src.message.queue import QueuedMessage
from src.config.config_manager import TelegramConfig


class TelegramBotSender:
    """
    Telegram Bot消息发送器
    
    功能:
    - 支持多种消息类型 (文本、图片、文档、视频等)
    - 自动重试机制
    - 速率限制
    - 批量发送
    """
    
    def __init__(self, config: TelegramConfig, rate_limiter: Optional[RateLimiter] = None):
        """
        初始化发送器
        
        Args:
            config: Telegram配置
            rate_limiter: 速率限制器
        """
        self.config = config
        self.rate_limiter = rate_limiter or RateLimiter()
        
        # 初始化Bot
        self.bot = TelegramBot(
            token=config.bot_token,
            base_url=config.api_server + "/bot",
            request=self._create_request_config()
        )
        
        # 状态信息
        self._is_ready = False
        self._stats = {
            'total_sent': 0,
            'total_failed': 0,
            'last_error': None,
            'start_time': datetime.now()
        }
        
        self.logger = logging.getLogger(__name__)
        
    def _create_request_config(self):
        """创建请求配置"""
        from telegram.request import HTTPXRequest
        return HTTPXRequest(
            connection_pool_size=10,
            connect_timeout=self.config.timeout,
            read_timeout=self.config.timeout,
        )
        
    async def initialize(self) -> bool:
        """
        初始化Bot连接
        
        Returns:
            是否初始化成功
        """
        try:
            # 获取Bot信息验证Token
            bot_info = await self.bot.get_me()
            self.logger.info(f"Bot初始化成功: @{bot_info.username} ({bot_info.first_name})")
            self._is_ready = True
            return True
            
        except Exception as e:
            self.logger.error(f"Bot初始化失败: {e}")
            self._stats['last_error'] = str(e)
            return False
            
    async def send_message(self, message: QueuedMessage) -> bool:
        """
        发送单条消息
        
        Args:
            message: 消息对象
            
        Returns:
            是否发送成功
        """
        if not self._is_ready:
            self.logger.warning("Bot未初始化，跳过发送")
            return False
            
        try:
            # 速率限制
            await self.rate_limiter.acquire(message.chat_id)
            
            # 根据消息类型发送
            success = await self._send_by_type(message)
            
            if success:
                self._stats['total_sent'] += 1
                self.logger.debug(f"消息发送成功: {message.id} -> {message.chat_id}")
            else:
                self._stats['total_failed'] += 1
                
            return success
            
        except RetryAfter as e:
            # Telegram要求等待
            self.logger.warning(f"发送被限制，等待 {e.retry_after}s: {message.id}")
            await asyncio.sleep(e.retry_after)
            return False
            
        except (BadRequest, Forbidden) as e:
            # 永久性错误，不重试
            self.logger.error(f"永久性发送错误: {message.id}, {e}")
            self._stats['total_failed'] += 1
            self._stats['last_error'] = str(e)
            return False
            
        except Exception as e:
            # 临时性错误，可以重试
            self.logger.error(f"发送异常: {message.id}, {e}")
            self._stats['last_error'] = str(e)
            return False
            
    async def _send_by_type(self, message: QueuedMessage) -> bool:
        """根据消息类型发送消息"""
        try:
            if message.message_type == "text":
                await self.bot.send_message(
                    chat_id=message.chat_id,
                    text=message.content,
                    parse_mode=message.parse_mode,
                    reply_to_message_id=message.reply_to_message_id
                )
                
            elif message.message_type == "photo":
                if message.file_path:
                    # 从文件发送图片
                    async with aiofiles.open(message.file_path, 'rb') as f:
                        photo_data = await f.read()
                    
                    await self.bot.send_photo(
                        chat_id=message.chat_id,
                        photo=photo_data,
                        caption=message.content,
                        parse_mode=message.parse_mode,
                        reply_to_message_id=message.reply_to_message_id
                    )
                else:
                    # URL或文件ID
                    await self.bot.send_photo(
                        chat_id=message.chat_id,
                        photo=message.content,
                        parse_mode=message.parse_mode,
                        reply_to_message_id=message.reply_to_message_id
                    )
                    
            elif message.message_type == "document":
                if message.file_path:
                    # 从文件发送文档
                    async with aiofiles.open(message.file_path, 'rb') as f:
                        document_data = await f.read()
                        
                    await self.bot.send_document(
                        chat_id=message.chat_id,
                        document=document_data,
                        caption=message.content,
                        parse_mode=message.parse_mode,
                        reply_to_message_id=message.reply_to_message_id
                    )
                else:
                    await self.bot.send_document(
                        chat_id=message.chat_id,
                        document=message.content,
                        parse_mode=message.parse_mode,
                        reply_to_message_id=message.reply_to_message_id
                    )
                    
            elif message.message_type == "video":
                if message.file_path:
                    async with aiofiles.open(message.file_path, 'rb') as f:
                        video_data = await f.read()
                        
                    await self.bot.send_video(
                        chat_id=message.chat_id,
                        video=video_data,
                        caption=message.content,
                        parse_mode=message.parse_mode,
                        reply_to_message_id=message.reply_to_message_id
                    )
                else:
                    await self.bot.send_video(
                        chat_id=message.chat_id,
                        video=message.content,
                        parse_mode=message.parse_mode,
                        reply_to_message_id=message.reply_to_message_id
                    )
                    
            elif message.message_type == "audio":
                if message.file_path:
                    async with aiofiles.open(message.file_path, 'rb') as f:
                        audio_data = await f.read()
                        
                    await self.bot.send_audio(
                        chat_id=message.chat_id,
                        audio=audio_data,
                        caption=message.content,
                        parse_mode=message.parse_mode,
                        reply_to_message_id=message.reply_to_message_id
                    )
                else:
                    await self.bot.send_audio(
                        chat_id=message.chat_id,
                        audio=message.content,
                        parse_mode=message.parse_mode,
                        reply_to_message_id=message.reply_to_message_id
                    )
            else:
                self.logger.error(f"不支持的消息类型: {message.message_type}")
                return False
                
            return True
            
        except Exception as e:
            self.logger.error(f"发送消息失败: {e}")
            raise
            
    async def send_batch_messages(self, messages: List[QueuedMessage]) -> Dict[str, Any]:
        """
        批量发送消息
        
        Args:
            messages: 消息列表
            
        Returns:
            发送结果统计
        """
        results = {
            'total': len(messages),
            'success': 0,
            'failed': 0,
            'errors': []
        }
        
        for message in messages:
            try:
                success = await self.send_message(message)
                if success:
                    results['success'] += 1
                else:
                    results['failed'] += 1
                    
            except Exception as e:
                results['failed'] += 1
                results['errors'].append({
                    'message_id': message.id,
                    'error': str(e)
                })
                
        return results
        
    async def get_bot_info(self) -> Optional[Dict[str, Any]]:
        """
        获取Bot信息
        
        Returns:
            Bot信息字典
        """
        try:
            bot_info = await self.bot.get_me()
            return {
                'id': bot_info.id,
                'username': bot_info.username,
                'first_name': bot_info.first_name,
                'is_bot': bot_info.is_bot,
                'can_join_groups': bot_info.can_join_groups,
                'can_read_all_group_messages': bot_info.can_read_all_group_messages,
                'supports_inline_queries': bot_info.supports_inline_queries
            }
        except Exception as e:
            self.logger.error(f"获取Bot信息失败: {e}")
            return None
            
    async def test_connection(self) -> bool:
        """
        测试连接
        
        Returns:
            是否连接成功
        """
        try:
            await self.bot.get_me()
            return True
        except Exception as e:
            self.logger.error(f"连接测试失败: {e}")
            return False
            
    def get_stats(self) -> Dict[str, Any]:
        """获取发送统计"""
        uptime = datetime.now() - self._stats['start_time']
        return {
            'is_ready': self._is_ready,
            'total_sent': self._stats['total_sent'],
            'total_failed': self._stats['total_failed'],
            'success_rate': (
                self._stats['total_sent'] / 
                max(1, self._stats['total_sent'] + self._stats['total_failed'])
            ),
            'uptime_seconds': int(uptime.total_seconds()),
            'last_error': self._stats['last_error']
        }
        
    async def shutdown(self) -> None:
        """关闭发送器"""
        self.logger.info("Telegram Bot发送器正在关闭...")
        self._is_ready = False
        
        # 关闭HTTP连接
        if hasattr(self.bot, '_request') and self.bot._request:
            await self.bot._request.shutdown()
            
        self.logger.info("Telegram Bot发送器已关闭")


# 工具函数
def detect_message_type(file_path: str) -> str:
    """
    根据文件扩展名检测消息类型
    
    Args:
        file_path: 文件路径
        
    Returns:
        消息类型
    """
    path = Path(file_path)
    suffix = path.suffix.lower()
    
    # 图片类型
    if suffix in ['.jpg', '.jpeg', '.png', '.gif', '.webp']:
        return 'photo'
        
    # 视频类型
    elif suffix in ['.mp4', '.avi', '.mov', '.mkv', '.webm']:
        return 'video'
        
    # 音频类型
    elif suffix in ['.mp3', '.wav', '.ogg', '.m4a', '.flac']:
        return 'audio'
        
    # 其他文件类型
    else:
        return 'document'


def format_file_size(size_bytes: int) -> str:
    """
    格式化文件大小
    
    Args:
        size_bytes: 字节数
        
    Returns:
        格式化的大小字符串
    """
    if size_bytes == 0:
        return "0B"
        
    size_names = ["B", "KB", "MB", "GB", "TB"]
    i = 0
    
    while size_bytes >= 1024 and i < len(size_names) - 1:
        size_bytes /= 1024.0
        i += 1
        
    return f"{size_bytes:.1f}{size_names[i]}"