"""
个人账号消息发送器 - 基于Pyrogram
"""
import asyncio
import logging
from typing import Dict, List, Optional, Any, Union
from pathlib import Path
import aiofiles
from datetime import datetime
import time

from pyrogram import Client, types, enums
from pyrogram.errors import (
    FloodWait, AuthKeyUnregistered, UserDeactivated, 
    SessionPasswordNeeded, PhoneCodeInvalid, PhoneNumberInvalid,
    ChatWriteForbidden, MessageNotModified, RPCError
)

from config_manager import TelegramConfig, RateLimitConfig


class TokenBucket:
    """令牌桶速率限制器"""
    
    def __init__(self, capacity: int, refill_rate: float):
        self.capacity = capacity
        self.tokens = capacity
        self.refill_rate = refill_rate
        self.last_refill = time.time()
        self._lock = asyncio.Lock()
        
    async def acquire(self, tokens: int = 1) -> None:
        async with self._lock:
            await self._refill()
            
            while self.tokens < tokens:
                wait_time = (tokens - self.tokens) / self.refill_rate
                await asyncio.sleep(wait_time)
                await self._refill()
                
            self.tokens -= tokens
            
    async def _refill(self) -> None:
        now = time.time()
        time_passed = now - self.last_refill
        tokens_to_add = time_passed * self.refill_rate
        
        self.tokens = min(self.capacity, self.tokens + tokens_to_add)
        self.last_refill = now


class PersonalSender:
    """
    个人账号消息发送器
    
    基于Pyrogram实现，支持:
    - 多种消息类型
    - 速率限制
    - 自动重试
    - 会话管理
    """
    
    def __init__(self, telegram_config: TelegramConfig, rate_limit_config: RateLimitConfig):
        self.config = telegram_config
        self.rate_config = rate_limit_config
        
        # 初始化Pyrogram客户端
        self.client = Client(
            name=telegram_config.session_name,
            api_id=telegram_config.api_id,
            api_hash=telegram_config.api_hash,
            phone_number=telegram_config.phone_number,
            device_model=telegram_config.device_model,
            system_version=telegram_config.system_version,
            app_version=telegram_config.app_version,
            lang_code=telegram_config.lang_code,
            workdir="data/",  # 会话文件存储目录
        )
        
        # 速率限制器
        self.rate_limiter = TokenBucket(
            capacity=rate_limit_config.burst_size,
            refill_rate=rate_limit_config.messages_per_second
        )
        
        # 状态信息
        self._is_connected = False
        self._user_info: Optional[types.User] = None
        
        # 统计信息
        self._stats = {
            'total_sent': 0,
            'total_failed': 0,
            'flood_waits': 0,
            'last_error': None,
            'start_time': datetime.now()
        }
        
        self.logger = logging.getLogger(__name__)
        
    async def connect(self) -> bool:
        """
        连接到Telegram
        
        Returns:
            是否连接成功
        """
        try:
            await self.client.start()
            
            # 获取用户信息
            self._user_info = await self.client.get_me()
            self._is_connected = True
            
            self.logger.info(
                f"已连接到Telegram - 用户: {self._user_info.first_name} "
                f"(@{self._user_info.username}) - ID: {self._user_info.id}"
            )
            
            return True
            
        except SessionPasswordNeeded:
            self.logger.error("账号需要两步验证密码")
            return False
            
        except (AuthKeyUnregistered, UserDeactivated):
            self.logger.error("账号已注销或被禁用")  
            return False
            
        except PhoneNumberInvalid:
            self.logger.error("手机号无效")
            return False
            
        except Exception as e:
            self.logger.error(f"连接失败: {e}")
            self._stats['last_error'] = str(e)
            return False
            
    async def disconnect(self) -> None:
        """断开连接"""
        try:
            if self._is_connected:
                await self.client.stop()
                self._is_connected = False
                self.logger.info("已断开Telegram连接")
        except Exception as e:
            self.logger.error(f"断开连接时出错: {e}")
            
    async def send_text_message(self, chat_id: Union[int, str], text: str, 
                               parse_mode: Optional[enums.ParseMode] = None,
                               reply_to_message_id: Optional[int] = None,
                               disable_web_page_preview: bool = True) -> bool:
        """
        发送文本消息
        
        Args:
            chat_id: 聊天ID或用户名
            text: 消息文本
            parse_mode: 解析模式 (HTML, Markdown等)
            reply_to_message_id: 回复的消息ID
            disable_web_page_preview: 禁用网页预览
            
        Returns:
            是否发送成功
        """
        if not self._is_connected:
            self.logger.warning("客户端未连接")
            return False
            
        try:
            # 速率限制
            await self.rate_limiter.acquire()
            
            # 发送消息
            message = await self.client.send_message(
                chat_id=chat_id,
                text=text,
                parse_mode=parse_mode,
                reply_to_message_id=reply_to_message_id,
                disable_web_page_preview=disable_web_page_preview
            )
            
            self._stats['total_sent'] += 1
            self.logger.debug(f"文本消息发送成功: {message.id} -> {chat_id}")
            return True
            
        except FloodWait as e:
            self.logger.warning(f"触发限流，等待 {e.x} 秒: {chat_id}")
            self._stats['flood_waits'] += 1
            await asyncio.sleep(e.x)
            return False
            
        except ChatWriteForbidden:
            self.logger.error(f"无权限发送消息到: {chat_id}")
            self._stats['total_failed'] += 1
            return False
            
        except Exception as e:
            self.logger.error(f"发送文本消息失败: {e}")
            self._stats['total_failed'] += 1
            self._stats['last_error'] = str(e)
            return False
            
    async def send_photo_message(self, chat_id: Union[int, str], 
                                photo_path: str, caption: str = "",
                                parse_mode: Optional[enums.ParseMode] = None,
                                reply_to_message_id: Optional[int] = None) -> bool:
        """
        发送图片消息
        
        Args:
            chat_id: 聊天ID或用户名
            photo_path: 图片文件路径
            caption: 图片说明
            parse_mode: 解析模式
            reply_to_message_id: 回复的消息ID
            
        Returns:
            是否发送成功
        """
        if not self._is_connected:
            self.logger.warning("客户端未连接")
            return False
            
        try:
            # 检查文件是否存在
            photo_file = Path(photo_path)
            if not photo_file.exists():
                self.logger.error(f"图片文件不存在: {photo_path}")
                return False
                
            # 速率限制
            await self.rate_limiter.acquire()
            
            # 发送图片
            message = await self.client.send_photo(
                chat_id=chat_id,
                photo=photo_path,
                caption=caption,
                parse_mode=parse_mode,
                reply_to_message_id=reply_to_message_id
            )
            
            self._stats['total_sent'] += 1
            self.logger.debug(f"图片消息发送成功: {message.id} -> {chat_id}")
            return True
            
        except FloodWait as e:
            self.logger.warning(f"触发限流，等待 {e.x} 秒: {chat_id}")
            self._stats['flood_waits'] += 1
            await asyncio.sleep(e.x)
            return False
            
        except Exception as e:
            self.logger.error(f"发送图片消息失败: {e}")
            self._stats['total_failed'] += 1
            self._stats['last_error'] = str(e)
            return False
            
    async def send_document_message(self, chat_id: Union[int, str], 
                                   document_path: str, caption: str = "",
                                   parse_mode: Optional[enums.ParseMode] = None,
                                   reply_to_message_id: Optional[int] = None) -> bool:
        """
        发送文档消息
        
        Args:
            chat_id: 聊天ID或用户名
            document_path: 文档文件路径
            caption: 文档说明
            parse_mode: 解析模式
            reply_to_message_id: 回复的消息ID
            
        Returns:
            是否发送成功
        """
        if not self._is_connected:
            self.logger.warning("客户端未连接")
            return False
            
        try:
            # 检查文件是否存在
            doc_file = Path(document_path)
            if not doc_file.exists():
                self.logger.error(f"文档文件不存在: {document_path}")
                return False
                
            # 速率限制
            await self.rate_limiter.acquire()
            
            # 发送文档
            message = await self.client.send_document(
                chat_id=chat_id,
                document=document_path,
                caption=caption,
                parse_mode=parse_mode,
                reply_to_message_id=reply_to_message_id
            )
            
            self._stats['total_sent'] += 1
            self.logger.debug(f"文档消息发送成功: {message.id} -> {chat_id}")
            return True
            
        except FloodWait as e:
            self.logger.warning(f"触发限流，等待 {e.x} 秒: {chat_id}")
            self._stats['flood_waits'] += 1
            await asyncio.sleep(e.x)
            return False
            
        except Exception as e:
            self.logger.error(f"发送文档消息失败: {e}")
            self._stats['total_failed'] += 1
            self._stats['last_error'] = str(e)
            return False
            
    async def send_video_message(self, chat_id: Union[int, str], 
                                video_path: str, caption: str = "",
                                parse_mode: Optional[enums.ParseMode] = None,
                                reply_to_message_id: Optional[int] = None) -> bool:
        """
        发送视频消息
        
        Args:
            chat_id: 聊天ID或用户名
            video_path: 视频文件路径
            caption: 视频说明
            parse_mode: 解析模式
            reply_to_message_id: 回复的消息ID
            
        Returns:
            是否发送成功
        """
        if not self._is_connected:
            self.logger.warning("客户端未连接")
            return False
            
        try:
            # 检查文件是否存在
            video_file = Path(video_path)
            if not video_file.exists():
                self.logger.error(f"视频文件不存在: {video_path}")
                return False
                
            # 速率限制
            await self.rate_limiter.acquire()
            
            # 发送视频
            message = await self.client.send_video(
                chat_id=chat_id,
                video=video_path,
                caption=caption,
                parse_mode=parse_mode,
                reply_to_message_id=reply_to_message_id
            )
            
            self._stats['total_sent'] += 1
            self.logger.debug(f"视频消息发送成功: {message.id} -> {chat_id}")
            return True
            
        except FloodWait as e:
            self.logger.warning(f"触发限流，等待 {e.x} 秒: {chat_id}")
            self._stats['flood_waits'] += 1
            await asyncio.sleep(e.x)
            return False
            
        except Exception as e:
            self.logger.error(f"发送视频消息失败: {e}")
            self._stats['total_failed'] += 1
            self._stats['last_error'] = str(e)
            return False
            
    async def resolve_chat_id(self, chat_identifier: Union[int, str]) -> Optional[int]:
        """
        解析聊天ID
        
        Args:
            chat_identifier: 聊天标识符 (用户名、邀请链接等)
            
        Returns:
            聊天的数字ID，失败返回None
        """
        try:
            if isinstance(chat_identifier, int):
                return chat_identifier
                
            # 如果是用户名格式
            if isinstance(chat_identifier, str):
                if chat_identifier.startswith('@'):
                    chat_identifier = chat_identifier[1:]
                    
                chat = await self.client.get_chat(chat_identifier)
                return chat.id
                
        except Exception as e:
            self.logger.error(f"解析聊天ID失败 {chat_identifier}: {e}")
            return None
            
    async def get_chat_info(self, chat_id: Union[int, str]) -> Optional[Dict[str, Any]]:
        """
        获取聊天信息
        
        Args:
            chat_id: 聊天ID或用户名
            
        Returns:
            聊天信息字典
        """
        try:
            chat = await self.client.get_chat(chat_id)
            
            return {
                'id': chat.id,
                'type': str(chat.type),
                'title': getattr(chat, 'title', None),
                'username': getattr(chat, 'username', None),
                'first_name': getattr(chat, 'first_name', None),
                'last_name': getattr(chat, 'last_name', None),
                'members_count': getattr(chat, 'members_count', None),
                'description': getattr(chat, 'description', None)
            }
            
        except Exception as e:
            self.logger.error(f"获取聊天信息失败 {chat_id}: {e}")
            return None
            
    def get_user_info(self) -> Optional[Dict[str, Any]]:
        """获取当前用户信息"""
        if not self._user_info:
            return None
            
        return {
            'id': self._user_info.id,
            'username': self._user_info.username,
            'first_name': self._user_info.first_name,
            'last_name': self._user_info.last_name,
            'phone_number': self._user_info.phone_number,
            'is_verified': self._user_info.is_verified,
            'is_premium': self._user_info.is_premium
        }
        
    def get_stats(self) -> Dict[str, Any]:
        """获取统计信息"""
        uptime = datetime.now() - self._stats['start_time']
        total_messages = self._stats['total_sent'] + self._stats['total_failed']
        
        return {
            'is_connected': self._is_connected,
            'total_sent': self._stats['total_sent'],
            'total_failed': self._stats['total_failed'],
            'flood_waits': self._stats['flood_waits'],
            'success_rate': (
                self._stats['total_sent'] / max(1, total_messages)
            ),
            'uptime_seconds': int(uptime.total_seconds()),
            'last_error': self._stats['last_error'],
            'user_info': self.get_user_info()
        }
        
    async def test_connection(self) -> bool:
        """
        测试连接状态
        
        Returns:
            是否连接正常
        """
        try:
            if not self._is_connected:
                return False
                
            # 尝试获取自己的信息
            await self.client.get_me()
            return True
            
        except Exception as e:
            self.logger.error(f"连接测试失败: {e}")
            return False
            
    def is_connected(self) -> bool:
        """检查是否已连接"""
        return self._is_connected


# 工具函数
def detect_message_type(file_path: str) -> str:
    """
    根据文件扩展名检测消息类型
    
    Args:
        file_path: 文件路径
        
    Returns:
        消息类型 (text, photo, document, video, audio)
    """
    path = Path(file_path)
    suffix = path.suffix.lower()
    
    # 图片类型
    if suffix in ['.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp']:
        return 'photo'
        
    # 视频类型
    elif suffix in ['.mp4', '.avi', '.mov', '.mkv', '.webm', '.m4v']:
        return 'video'
        
    # 音频类型 (Pyrogram会自动处理)
    elif suffix in ['.mp3', '.wav', '.ogg', '.m4a', '.flac', '.aac']:
        return 'audio'
        
    # 文本类型
    elif suffix in ['.txt', '.md', '.json', '.csv', '.yaml', '.yml']:
        return 'text'
        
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