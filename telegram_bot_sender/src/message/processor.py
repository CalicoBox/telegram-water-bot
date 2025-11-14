"""
消息处理器 - 负责从文件读取消息内容并处理为可发送格式
"""
import os
import csv
import json
import pandas as pd
from typing import Dict, List, Any, Optional, Union, Tuple
from pathlib import Path
from dataclasses import dataclass
from datetime import datetime
import logging
import mimetypes
import random

from .template import TemplateEngine
from .queue import QueuedMessage, MessageQueue


@dataclass
class MessageFile:
    """消息文件信息"""
    path: str
    format: str
    encoding: str = "utf-8"
    last_modified: Optional[datetime] = None
    

@dataclass
class ProcessedMessage:
    """处理后的消息"""
    content: str
    message_type: str
    file_path: Optional[str] = None
    parse_mode: Optional[str] = None
    metadata: Dict[str, Any] = None


class MessageProcessor:
    """
    消息处理器
    
    功能:
    - 支持多种文件格式 (TXT, JSON, CSV, MD)
    - 消息模板变量替换
    - 自动检测消息类型
    - 文件监控和热重载
    """
    
    def __init__(self, template_engine: Optional[TemplateEngine] = None):
        """
        初始化消息处理器
        
        Args:
            template_engine: 模板引擎实例
        """
        self.template_engine = template_engine or TemplateEngine()
        self._file_cache: Dict[str, MessageFile] = {}
        self.logger = logging.getLogger(__name__)
        
        # 支持的文件格式处理器
        self._format_handlers = {
            '.txt': self._process_text_file,
            '.json': self._process_json_file,
            '.csv': self._process_csv_file,
            '.md': self._process_markdown_file,
            '.xlsx': self._process_excel_file,
            '.xls': self._process_excel_file,
        }
        
        # 支持的消息类型
        self._message_types = {
            'text': self._create_text_message,
            'photo': self._create_photo_message,
            'document': self._create_document_message,
            'audio': self._create_audio_message,
            'video': self._create_video_message,
        }
        
    async def process_message_file(self, 
                                   file_path: str, 
                                   message_type: str = "auto",
                                   template_variables: Optional[Dict[str, Any]] = None,
                                   force_reload: bool = False) -> List[ProcessedMessage]:
        """
        处理消息文件
        
        Args:
            file_path: 消息文件路径
            message_type: 消息类型 (auto, text, photo, document等)
            template_variables: 模板变量
            force_reload: 强制重新加载文件
            
        Returns:
            处理后的消息列表
        """
        try:
            file_path = Path(file_path).resolve()
            
            # 检查文件是否存在
            if not file_path.exists():
                raise FileNotFoundError(f"消息文件不存在: {file_path}")
                
            # 检查是否需要重新加载
            if not force_reload and await self._should_use_cache(file_path):
                self.logger.debug(f"使用缓存的文件内容: {file_path}")
            else:
                await self._load_file_to_cache(file_path)
                
            # 获取文件信息
            file_info = self._file_cache[str(file_path)]
            
            # 处理文件内容
            messages = await self._process_file_content(file_info, message_type, template_variables)
            
            self.logger.info(f"成功处理消息文件: {file_path}, 生成 {len(messages)} 条消息")
            return messages
            
        except Exception as e:
            self.logger.error(f"处理消息文件失败: {file_path}, 错误: {e}")
            raise
            
    async def _should_use_cache(self, file_path: Path) -> bool:
        """检查是否应该使用缓存"""
        file_path_str = str(file_path)
        
        if file_path_str not in self._file_cache:
            return False
            
        try:
            current_mtime = datetime.fromtimestamp(file_path.stat().st_mtime)
            cached_mtime = self._file_cache[file_path_str].last_modified
            return cached_mtime and current_mtime <= cached_mtime
        except OSError:
            return False
            
    async def _load_file_to_cache(self, file_path: Path) -> None:
        """加载文件到缓存"""
        try:
            # 检测文件格式
            file_format = file_path.suffix.lower()
            
            if file_format not in self._format_handlers:
                # 尝试通过MIME类型检测
                mime_type, _ = mimetypes.guess_type(str(file_path))
                if mime_type and mime_type.startswith('text/'):
                    file_format = '.txt'
                else:
                    raise ValueError(f"不支持的文件格式: {file_format}")
                    
            # 检测编码
            encoding = self._detect_encoding(file_path)
            
            # 创建文件信息
            file_info = MessageFile(
                path=str(file_path),
                format=file_format,
                encoding=encoding,
                last_modified=datetime.fromtimestamp(file_path.stat().st_mtime)
            )
            
            self._file_cache[str(file_path)] = file_info
            
        except Exception as e:
            raise ValueError(f"加载文件失败: {e}")
            
    def _detect_encoding(self, file_path: Path) -> str:
        """检测文件编码"""
        try:
            import chardet
            
            with open(file_path, 'rb') as f:
                raw_data = f.read(8192)
                
            result = chardet.detect(raw_data)
            encoding = result.get('encoding', 'utf-8')
            
            # 常见编码转换
            if encoding.lower() in ['gb2312', 'gbk']:
                encoding = 'gbk'
            elif encoding.lower().startswith('utf-8'):
                encoding = 'utf-8'
                
            return encoding
            
        except ImportError:
            # 如果没有chardet，使用默认编码
            return 'utf-8'
        except Exception:
            return 'utf-8'
            
    async def _process_file_content(self, 
                                    file_info: MessageFile, 
                                    message_type: str,
                                    template_variables: Optional[Dict[str, Any]]) -> List[ProcessedMessage]:
        """处理文件内容"""
        handler = self._format_handlers.get(file_info.format)
        if not handler:
            raise ValueError(f"不支持的文件格式: {file_info.format}")
            
        # 读取并处理文件
        raw_messages = await handler(file_info)
        
        # 处理每个消息
        processed_messages = []
        for raw_msg in raw_messages:
            processed = await self._process_single_message(
                raw_msg, message_type, template_variables or {}
            )
            processed_messages.append(processed)
            
        return processed_messages
        
    async def _process_single_message(self, 
                                      raw_message: Dict[str, Any], 
                                      message_type: str,
                                      template_variables: Dict[str, Any]) -> ProcessedMessage:
        """处理单个消息"""
        # 应用模板变量
        content = raw_message.get('content', '')
        if content and isinstance(content, str):
            # 合并消息特定变量
            msg_variables = dict(template_variables)
            msg_variables.update(raw_message.get('variables', {}))
            
            content = self.template_engine.render(content, msg_variables)
            
        # 自动检测消息类型
        if message_type == "auto":
            detected_type = self._detect_message_type(raw_message)
        else:
            detected_type = message_type
            
        # 创建处理后的消息
        processed = ProcessedMessage(
            content=content,
            message_type=detected_type,
            file_path=raw_message.get('file_path'),
            parse_mode=raw_message.get('parse_mode'),
            metadata=raw_message.get('metadata', {})
        )
        
        return processed
        
    def _detect_message_type(self, message_data: Dict[str, Any]) -> str:
        """自动检测消息类型"""
        # 如果指定了文件路径，根据文件类型判断
        file_path = message_data.get('file_path')
        if file_path and Path(file_path).exists():
            mime_type, _ = mimetypes.guess_type(file_path)
            if mime_type:
                if mime_type.startswith('image/'):
                    return 'photo'
                elif mime_type.startswith('audio/'):
                    return 'audio'
                elif mime_type.startswith('video/'):
                    return 'video'
                else:
                    return 'document'
                    
        # 根据内容判断
        content = message_data.get('content', '')
        if not content:
            return 'text'
            
        # 检查是否包含Markdown格式
        if any(marker in content for marker in ['**', '*', '__', '_', '`', '```']):
            return 'text'  # Telegram支持Markdown
            
        return 'text'
        
    async def _process_text_file(self, file_info: MessageFile) -> List[Dict[str, Any]]:
        """处理文本文件"""
        try:
            with open(file_info.path, 'r', encoding=file_info.encoding) as f:
                content = f.read().strip()
                
            if not content:
                return []
                
            # 按行分割或整个文件作为一条消息
            if '\\n\\n' in content or len(content.split('\\n')) > 10:
                # 按双换行分割为多条消息
                messages = [msg.strip() for msg in content.split('\\n\\n') if msg.strip()]
            else:
                # 整个文件作为一条消息
                messages = [content]
                
            return [{'content': msg, 'parse_mode': 'Markdown'} for msg in messages]
            
        except Exception as e:
            raise ValueError(f"读取文本文件失败: {e}")
            
    async def _process_json_file(self, file_info: MessageFile) -> List[Dict[str, Any]]:
        """处理JSON文件"""
        try:
            with open(file_info.path, 'r', encoding=file_info.encoding) as f:
                data = json.load(f)
                
            if isinstance(data, list):
                return data
            elif isinstance(data, dict):
                if 'messages' in data:
                    return data['messages']
                else:
                    return [data]
            else:
                return [{'content': str(data)}]
                
        except Exception as e:
            raise ValueError(f"读取JSON文件失败: {e}")
            
    async def _process_csv_file(self, file_info: MessageFile) -> List[Dict[str, Any]]:
        """处理CSV文件"""
        try:
            messages = []
            
            with open(file_info.path, 'r', encoding=file_info.encoding, newline='') as f:
                reader = csv.DictReader(f)
                
                for row in reader:
                    # 查找内容字段
                    content_field = None
                    for field in ['content', 'message', 'text', 'body']:
                        if field in row:
                            content_field = field
                            break
                            
                    if not content_field:
                        # 如果没找到标准字段，使用第一个字段
                        content_field = reader.fieldnames[0] if reader.fieldnames else None
                        
                    if content_field and row[content_field]:
                        message_data = {
                            'content': row[content_field],
                            'variables': dict(row)  # 所有字段都可以作为模板变量
                        }
                        
                        # 检查其他特殊字段
                        if 'type' in row:
                            message_data['message_type'] = row['type']
                        if 'file_path' in row:
                            message_data['file_path'] = row['file_path']
                        if 'parse_mode' in row:
                            message_data['parse_mode'] = row['parse_mode']
                            
                        messages.append(message_data)
                        
            return messages
            
        except Exception as e:
            raise ValueError(f"读取CSV文件失败: {e}")
            
    async def _process_markdown_file(self, file_info: MessageFile) -> List[Dict[str, Any]]:
        """处理Markdown文件"""
        try:
            with open(file_info.path, 'r', encoding=file_info.encoding) as f:
                content = f.read().strip()
                
            if not content:
                return []
                
            # 按标题分割消息
            import re
            sections = re.split(r'\\n#{1,6}\\s+', content)
            messages = []
            
            for section in sections:
                section = section.strip()
                if section:
                    messages.append({
                        'content': section,
                        'parse_mode': 'Markdown'
                    })
                    
            return messages if messages else [{'content': content, 'parse_mode': 'Markdown'}]
            
        except Exception as e:
            raise ValueError(f"读取Markdown文件失败: {e}")
            
    async def _process_excel_file(self, file_info: MessageFile) -> List[Dict[str, Any]]:
        """处理Excel文件"""
        try:
            df = pd.read_excel(file_info.path)
            messages = []
            
            for _, row in df.iterrows():
                # 查找内容字段
                content_field = None
                for field in ['content', 'message', 'text', 'body']:
                    if field in df.columns:
                        content_field = field
                        break
                        
                if not content_field:
                    content_field = df.columns[0]
                    
                content = row[content_field]
                if pd.notna(content) and str(content).strip():
                    message_data = {
                        'content': str(content),
                        'variables': {col: row[col] for col in df.columns if pd.notna(row[col])}
                    }
                    messages.append(message_data)
                    
            return messages
            
        except Exception as e:
            raise ValueError(f"读取Excel文件失败: {e}")
            
    def clear_cache(self) -> None:
        """清空文件缓存"""
        self._file_cache.clear()
        self.logger.info("已清空文件缓存")
        
    def get_cache_info(self) -> Dict[str, Any]:
        """获取缓存信息"""
        return {
            'cached_files': len(self._file_cache),
            'files': [
                {
                    'path': info.path,
                    'format': info.format,
                    'encoding': info.encoding,
                    'last_modified': info.last_modified.isoformat() if info.last_modified else None
                }
                for info in self._file_cache.values()
            ]
        }