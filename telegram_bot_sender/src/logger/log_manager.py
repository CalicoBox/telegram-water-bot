"""
日志管理器 - 提供结构化日志记录和管理功能
"""
import os
import logging
import logging.handlers
from typing import Dict, Any, Optional, List
from datetime import datetime, timedelta
from pathlib import Path
import json
import threading
from dataclasses import dataclass, asdict
import gzip
import shutil

from ..config.config_manager import LoggingConfig


@dataclass
class LogEvent:
    """日志事件"""
    timestamp: str
    level: str
    logger: str
    message: str
    module: str = ""
    function: str = ""
    line: int = 0
    thread_id: int = 0
    task_name: str = ""
    chat_id: Optional[int] = None
    extra_data: Dict[str, Any] = None


class SensitiveDataFilter(logging.Filter):
    """敏感数据过滤器"""
    
    def __init__(self):
        super().__init__()
        self.sensitive_patterns = [
            'token', 'password', 'secret', 'key', 'auth',
            'bot_token', 'api_key', 'private_key'
        ]
        
    def filter(self, record):
        """过滤敏感数据"""
        if hasattr(record, 'msg') and isinstance(record.msg, str):
            # 简单的敏感信息遮蔽
            for pattern in self.sensitive_patterns:
                if pattern in record.msg.lower():
                    # 查找可能的token或密钥
                    import re
                    # 遮蔽看起来像token的字符串
                    record.msg = re.sub(r'([a-zA-Z0-9]{20,})', lambda m: m.group(1)[:4] + '*' * (len(m.group(1)) - 8) + m.group(1)[-4:], record.msg)
                    
        return True


class JSONFormatter(logging.Formatter):
    """JSON格式化器"""
    
    def format(self, record):
        """格式化日志记录为JSON"""
        log_event = LogEvent(
            timestamp=datetime.fromtimestamp(record.created).isoformat(),
            level=record.levelname,
            logger=record.name,
            message=record.getMessage(),
            module=record.module if hasattr(record, 'module') else '',
            function=record.funcName if hasattr(record, 'funcName') else '',
            line=record.lineno if hasattr(record, 'lineno') else 0,
            thread_id=record.thread if hasattr(record, 'thread') else 0,
            task_name=getattr(record, 'task_name', ''),
            chat_id=getattr(record, 'chat_id', None),
            extra_data=getattr(record, 'extra_data', None)
        )
        
        return json.dumps(asdict(log_event), ensure_ascii=False)


class LogManager:
    """
    日志管理器
    
    功能:
    - 结构化日志记录
    - 日志轮转和压缩
    - 敏感信息过滤
    - 日志查询和分析
    """
    
    def __init__(self, config: LoggingConfig):
        """
        初始化日志管理器
        
        Args:
            config: 日志配置
        """
        self.config = config
        self._handlers: Dict[str, logging.Handler] = {}
        self._loggers: Dict[str, logging.Logger] = {}
        self._log_events: List[LogEvent] = []
        self._lock = threading.RLock()
        
        # 确保日志目录存在
        log_dir = Path(config.file_path).parent
        log_dir.mkdir(parents=True, exist_ok=True)
        
        # 初始化根日志器
        self._setup_root_logger()
        
    def _setup_root_logger(self):
        """设置根日志器"""
        # 获取根日志器
        root_logger = logging.getLogger()
        root_logger.setLevel(getattr(logging, self.config.level.upper()))
        
        # 清除现有处理器
        for handler in root_logger.handlers[:]:
            root_logger.removeHandler(handler)
            
        # 添加文件处理器
        file_handler = self._create_file_handler()
        root_logger.addHandler(file_handler)
        
        # 添加控制台处理器
        console_handler = self._create_console_handler()
        root_logger.addHandler(console_handler)
        
        # 存储处理器引用
        self._handlers['file'] = file_handler
        self._handlers['console'] = console_handler
        
    def _create_file_handler(self) -> logging.Handler:
        """创建文件处理器"""
        handler = logging.handlers.RotatingFileHandler(
            filename=self.config.file_path,
            maxBytes=self.config.max_size,
            backupCount=self.config.backup_count,
            encoding='utf-8'
        )
        
        # 设置格式器
        if self.config.format.startswith('{'):
            # JSON格式
            formatter = JSONFormatter()
        else:
            # 普通格式
            formatter = logging.Formatter(self.config.format)
            
        handler.setFormatter(formatter)
        
        # 添加敏感数据过滤器
        handler.addFilter(SensitiveDataFilter())
        
        return handler
        
    def _create_console_handler(self) -> logging.Handler:
        """创建控制台处理器"""
        try:
            import colorlog
            
            handler = colorlog.StreamHandler()
            formatter = colorlog.ColoredFormatter(
                '%(log_color)s%(asctime)s - %(name)s - %(levelname)s - %(message)s',
                datefmt='%Y-%m-%d %H:%M:%S',
                log_colors={
                    'DEBUG': 'cyan',
                    'INFO': 'green',
                    'WARNING': 'yellow',
                    'ERROR': 'red',
                    'CRITICAL': 'red,bg_white',
                }
            )
            
        except ImportError:
            # 没有colorlog，使用普通处理器
            handler = logging.StreamHandler()
            formatter = logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
                datefmt='%Y-%m-%d %H:%M:%S'
            )
            
        handler.setFormatter(formatter)
        handler.addFilter(SensitiveDataFilter())
        
        return handler
        
    def get_logger(self, name: str) -> logging.Logger:
        """
        获取指定名称的日志器
        
        Args:
            name: 日志器名称
            
        Returns:
            日志器实例
        """
        if name not in self._loggers:
            logger = logging.getLogger(name)
            self._loggers[name] = logger
            
        return self._loggers[name]
        
    def log_task_event(self, 
                      level: str,
                      message: str,
                      task_name: str = "",
                      chat_id: Optional[int] = None,
                      extra_data: Optional[Dict[str, Any]] = None):
        """
        记录任务相关事件
        
        Args:
            level: 日志级别
            message: 日志消息
            task_name: 任务名称
            chat_id: 群组ID
            extra_data: 额外数据
        """
        logger = self.get_logger('task')
        
        # 创建日志记录
        log_record = logger.makeRecord(
            name=logger.name,
            level=getattr(logging, level.upper()),
            fn='',
            lno=0,
            msg=message,
            args=(),
            exc_info=None
        )
        
        # 添加额外属性
        log_record.task_name = task_name
        log_record.chat_id = chat_id
        log_record.extra_data = extra_data
        
        # 发送到处理器
        logger.handle(log_record)
        
        # 存储到内存 (用于查询)
        self._store_log_event(log_record)
        
    def log_message_event(self,
                         level: str,
                         message: str,
                         message_id: str = "",
                         chat_id: Optional[int] = None,
                         message_type: str = "",
                         extra_data: Optional[Dict[str, Any]] = None):
        """
        记录消息相关事件
        
        Args:
            level: 日志级别
            message: 日志消息
            message_id: 消息ID
            chat_id: 群组ID
            message_type: 消息类型
            extra_data: 额外数据
        """
        logger = self.get_logger('message')
        
        # 合并额外数据
        if not extra_data:
            extra_data = {}
        extra_data.update({
            'message_id': message_id,
            'message_type': message_type
        })
        
        self.log_task_event(level, message, '', chat_id, extra_data)
        
    def log_system_event(self,
                        level: str,
                        message: str,
                        component: str = "",
                        extra_data: Optional[Dict[str, Any]] = None):
        """
        记录系统相关事件
        
        Args:
            level: 日志级别
            message: 日志消息
            component: 组件名称
            extra_data: 额外数据
        """
        logger = self.get_logger('system')
        
        if not extra_data:
            extra_data = {}
        extra_data['component'] = component
        
        self.log_task_event(level, message, '', None, extra_data)
        
    def _store_log_event(self, record):
        """存储日志事件到内存"""
        with self._lock:
            event = LogEvent(
                timestamp=datetime.fromtimestamp(record.created).isoformat(),
                level=record.levelname,
                logger=record.name,
                message=record.getMessage(),
                module=getattr(record, 'module', ''),
                function=getattr(record, 'funcName', ''),
                line=getattr(record, 'lineno', 0),
                thread_id=getattr(record, 'thread', 0),
                task_name=getattr(record, 'task_name', ''),
                chat_id=getattr(record, 'chat_id', None),
                extra_data=getattr(record, 'extra_data', None)
            )
            
            self._log_events.append(event)
            
            # 限制内存中的事件数量
            if len(self._log_events) > 1000:
                self._log_events = self._log_events[-800:]  # 保留最近800条
                
    def query_logs(self,
                  level: Optional[str] = None,
                  logger_name: Optional[str] = None,
                  task_name: Optional[str] = None,
                  chat_id: Optional[int] = None,
                  start_time: Optional[datetime] = None,
                  end_time: Optional[datetime] = None,
                  limit: int = 100) -> List[LogEvent]:
        """
        查询日志事件
        
        Args:
            level: 日志级别过滤
            logger_name: 日志器名称过滤
            task_name: 任务名称过滤
            chat_id: 群组ID过滤
            start_time: 开始时间
            end_time: 结束时间
            limit: 返回记录数限制
            
        Returns:
            符合条件的日志事件列表
        """
        with self._lock:
            filtered_events = []
            
            for event in self._log_events:
                # 时间过滤
                if start_time or end_time:
                    event_time = datetime.fromisoformat(event.timestamp)
                    if start_time and event_time < start_time:
                        continue
                    if end_time and event_time > end_time:
                        continue
                        
                # 级别过滤
                if level and event.level != level.upper():
                    continue
                    
                # 日志器过滤
                if logger_name and event.logger != logger_name:
                    continue
                    
                # 任务名称过滤
                if task_name and event.task_name != task_name:
                    continue
                    
                # 群组ID过滤
                if chat_id is not None and event.chat_id != chat_id:
                    continue
                    
                filtered_events.append(event)
                
                # 限制结果数量
                if len(filtered_events) >= limit:
                    break
                    
            return filtered_events[-limit:]  # 返回最新的记录
            
    def get_log_statistics(self, hours: int = 24) -> Dict[str, Any]:
        """
        获取日志统计信息
        
        Args:
            hours: 统计时间范围(小时)
            
        Returns:
            统计信息字典
        """
        cutoff_time = datetime.now() - timedelta(hours=hours)
        
        with self._lock:
            recent_events = [
                event for event in self._log_events
                if datetime.fromisoformat(event.timestamp) >= cutoff_time
            ]
            
        # 按级别统计
        level_counts = {}
        logger_counts = {}
        task_counts = {}
        chat_counts = {}
        
        for event in recent_events:
            # 按级别
            level_counts[event.level] = level_counts.get(event.level, 0) + 1
            
            # 按日志器
            logger_counts[event.logger] = logger_counts.get(event.logger, 0) + 1
            
            # 按任务
            if event.task_name:
                task_counts[event.task_name] = task_counts.get(event.task_name, 0) + 1
                
            # 按群组
            if event.chat_id:
                chat_counts[event.chat_id] = chat_counts.get(event.chat_id, 0) + 1
                
        return {
            'time_range_hours': hours,
            'total_events': len(recent_events),
            'by_level': level_counts,
            'by_logger': logger_counts,
            'by_task': task_counts,
            'by_chat': chat_counts
        }
        
    def rotate_logs(self) -> Dict[str, Any]:
        """
        手动轮转日志文件
        
        Returns:
            轮转操作结果
        """
        result = {
            'rotated_files': [],
            'compressed_files': [],
            'errors': []
        }
        
        try:
            file_handler = self._handlers.get('file')
            if isinstance(file_handler, logging.handlers.RotatingFileHandler):
                file_handler.doRollover()
                result['rotated_files'].append(self.config.file_path)
                
                # 压缩旧日志文件
                log_dir = Path(self.config.file_path).parent
                log_name = Path(self.config.file_path).stem
                
                for i in range(1, self.config.backup_count + 1):
                    old_file = log_dir / f"{log_name}.{i}"
                    compressed_file = log_dir / f"{log_name}.{i}.gz"
                    
                    if old_file.exists() and not compressed_file.exists():
                        try:
                            with open(old_file, 'rb') as f_in:
                                with gzip.open(compressed_file, 'wb') as f_out:
                                    shutil.copyfileobj(f_in, f_out)
                                    
                            old_file.unlink()
                            result['compressed_files'].append(str(compressed_file))
                            
                        except Exception as e:
                            result['errors'].append(f"压缩文件失败 {old_file}: {e}")
                            
        except Exception as e:
            result['errors'].append(f"日志轮转失败: {e}")
            
        return result
        
    def clear_memory_logs(self, keep_recent: int = 100) -> int:
        """
        清理内存中的日志事件
        
        Args:
            keep_recent: 保留最近的事件数量
            
        Returns:
            清理的事件数量
        """
        with self._lock:
            before_count = len(self._log_events)
            self._log_events = self._log_events[-keep_recent:] if keep_recent > 0 else []
            cleared_count = before_count - len(self._log_events)
            
        return cleared_count
        
    def get_log_file_info(self) -> Dict[str, Any]:
        """获取日志文件信息"""
        file_path = Path(self.config.file_path)
        
        info = {
            'current_file': {
                'path': str(file_path),
                'exists': file_path.exists(),
                'size': 0,
                'modified': None
            },
            'backup_files': []
        }
        
        if file_path.exists():
            stat = file_path.stat()
            info['current_file']['size'] = stat.st_size
            info['current_file']['modified'] = datetime.fromtimestamp(stat.st_mtime).isoformat()
            
        # 查找备份文件
        log_dir = file_path.parent
        log_name = file_path.stem
        
        for i in range(1, self.config.backup_count + 1):
            backup_file = log_dir / f"{log_name}.{i}"
            compressed_file = log_dir / f"{log_name}.{i}.gz"
            
            for backup_path in [backup_file, compressed_file]:
                if backup_path.exists():
                    stat = backup_path.stat()
                    info['backup_files'].append({
                        'path': str(backup_path),
                        'size': stat.st_size,
                        'modified': datetime.fromtimestamp(stat.st_mtime).isoformat()
                    })
                    
        return info