"""
日志管理器
"""
import logging
import logging.handlers
from pathlib import Path
from typing import Optional
import colorlog

from config_manager import LoggingConfig


class LogManager:
    """日志管理器"""
    
    def __init__(self, config: LoggingConfig):
        self.config = config
        self._setup_logging()
        
    def _setup_logging(self) -> None:
        """设置日志配置"""
        # 确保日志目录存在
        log_file = Path(self.config.file_path)
        log_file.parent.mkdir(parents=True, exist_ok=True)
        
        # 获取根日志器
        logger = logging.getLogger()
        logger.setLevel(getattr(logging, self.config.level.upper()))
        
        # 清除现有的处理器
        logger.handlers.clear()
        
        # 控制台处理器（彩色输出）
        console_handler = colorlog.StreamHandler()
        console_formatter = colorlog.ColoredFormatter(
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
        console_handler.setFormatter(console_formatter)
        logger.addHandler(console_handler)
        
        # 文件处理器（轮转日志）
        file_handler = logging.handlers.RotatingFileHandler(
            filename=self.config.file_path,
            maxBytes=self.config.max_size,
            backupCount=self.config.backup_count,
            encoding='utf-8'
        )
        file_formatter = logging.Formatter(self.config.format)
        file_handler.setFormatter(file_formatter)
        logger.addHandler(file_handler)
        
        # 设置第三方库日志级别
        logging.getLogger('pyrogram').setLevel(logging.WARNING)
        logging.getLogger('apscheduler').setLevel(logging.WARNING)
        
    def get_logger(self, name: str) -> logging.Logger:
        """获取日志器"""
        return logging.getLogger(name)