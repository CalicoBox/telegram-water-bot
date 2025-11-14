"""
配置管理器 - 负责配置文件的加载、验证和管理
"""
import os
import sys
import yaml
import json
from typing import Dict, Any, Optional, List, Union
from pathlib import Path
from dataclasses import dataclass, asdict
from datetime import datetime
import threading
import time

from .security import SecurityManager


@dataclass
class TelegramConfig:
    """Telegram配置"""
    bot_token: str
    chat_ids: List[Union[int, str]]
    api_server: str = "https://api.telegram.org"
    timeout: int = 30
    retry_attempts: int = 3
    

@dataclass
class SchedulerConfig:
    """调度器配置"""
    enabled: bool = True
    timezone: str = "Asia/Shanghai"
    max_workers: int = 5
    

@dataclass
class ScheduleRule:
    """调度规则"""
    name: str
    cron: Optional[str] = None
    interval: Optional[int] = None
    enabled: bool = True
    

@dataclass
class MessageConfig:
    """消息配置"""
    source_file: str
    message_type: str = "text"
    template_variables: Dict[str, Any] = None
    

@dataclass
class TaskConfig:
    """任务配置"""
    name: str
    description: str = ""
    schedule: ScheduleRule = None
    message: MessageConfig = None
    target_chats: List[Union[int, str]] = None
    enabled: bool = True
    

@dataclass
class LoggingConfig:
    """日志配置"""
    level: str = "INFO"
    file_path: str = "logs/bot.log"
    max_size: int = 10 * 1024 * 1024  # 10MB
    backup_count: int = 5
    format: str = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    

@dataclass
class SecurityConfig:
    """安全配置"""
    encrypt_config: bool = True
    master_password_env: str = "BOT_MASTER_PASSWORD"
    allowed_file_extensions: List[str] = None
    

@dataclass
class AppConfig:
    """应用主配置"""
    telegram: TelegramConfig
    scheduler: SchedulerConfig = None
    tasks: List[TaskConfig] = None
    logging: LoggingConfig = None
    security: SecurityConfig = None
    

class ConfigManager:
    """
    配置管理器
    
    功能:
    - 加载和验证YAML配置文件
    - 支持配置文件加密
    - 配置热重载
    - 环境变量覆盖
    - 配置数据验证
    """
    
    def __init__(self, config_path: str, security_manager: Optional[SecurityManager] = None):
        """
        初始化配置管理器
        
        Args:
            config_path: 配置文件路径
            security_manager: 安全管理器实例
        """
        self.config_path = Path(config_path)
        self.security_manager = security_manager or SecurityManager()
        self._config: Optional[AppConfig] = None
        self._last_modified = 0
        self._lock = threading.RLock()
        
        # 默认配置
        self._default_config = {
            'scheduler': {
                'enabled': True,
                'timezone': 'Asia/Shanghai',
                'max_workers': 5
            },
            'logging': {
                'level': 'INFO',
                'file_path': 'logs/bot.log',
                'max_size': 10485760,
                'backup_count': 5,
                'format': '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
            },
            'security': {
                'encrypt_config': False,
                'master_password_env': 'BOT_MASTER_PASSWORD',
                'allowed_file_extensions': ['.txt', '.json', '.csv', '.md']
            }
        }
        
    def load_config(self, force_reload: bool = False) -> AppConfig:
        """
        加载配置文件
        
        Args:
            force_reload: 强制重新加载
            
        Returns:
            应用配置对象
        """
        with self._lock:
            try:
                if not force_reload and self._config and not self._is_config_modified():
                    return self._config
                    
                if not self.config_path.exists():
                    raise FileNotFoundError(f"配置文件不存在: {self.config_path}")
                    
                with open(self.config_path, 'r', encoding='utf-8') as f:
                    config_data = yaml.safe_load(f)
                    
                if not config_data:
                    raise ValueError("配置文件为空或格式错误")
                    
                # 检查是否为加密配置
                if self._is_encrypted_config(config_data):
                    config_data = self._decrypt_config(config_data)
                    
                # 合并默认配置
                config_data = self._merge_default_config(config_data)
                
                # 环境变量覆盖
                config_data = self._apply_env_overrides(config_data)
                
                # 验证配置
                self._validate_config(config_data)
                
                # 转换为配置对象
                self._config = self._dict_to_config(config_data)
                self._last_modified = self.config_path.stat().st_mtime
                
                return self._config
                
            except Exception as e:
                raise ValueError(f"加载配置文件失败: {e}")
                
    def save_config(self, config: AppConfig, encrypt: bool = None) -> None:
        """
        保存配置到文件
        
        Args:
            config: 配置对象
            encrypt: 是否加密保存
        """
        with self._lock:
            try:
                config_dict = asdict(config)
                
                # 决定是否加密
                if encrypt is None:
                    encrypt = config.security and config.security.encrypt_config
                    
                if encrypt:
                    config_dict = self._encrypt_config(config_dict)
                    
                # 创建目录
                self.config_path.parent.mkdir(parents=True, exist_ok=True)
                
                with open(self.config_path, 'w', encoding='utf-8') as f:
                    yaml.dump(config_dict, f, default_flow_style=False, 
                             allow_unicode=True, indent=2)
                             
                # 设置安全权限
                self.security_manager.secure_file_permissions(str(self.config_path))
                
            except Exception as e:
                raise ValueError(f"保存配置文件失败: {e}")
                
    def get_config(self) -> AppConfig:
        """获取当前配置"""
        if not self._config:
            return self.load_config()
        return self._config
        
    def reload_if_modified(self) -> bool:
        """如果配置文件被修改则重新加载"""
        if self._is_config_modified():
            self.load_config(force_reload=True)
            return True
        return False
        
    def _is_config_modified(self) -> bool:
        """检查配置文件是否被修改"""
        try:
            current_modified = self.config_path.stat().st_mtime
            return current_modified > self._last_modified
        except FileNotFoundError:
            return False
            
    def _is_encrypted_config(self, config_data: Dict) -> bool:
        """检查配置是否已加密"""
        return isinstance(config_data, dict) and config_data.get('_encrypted') is True
        
    def _encrypt_config(self, config_data: Dict) -> Dict:
        """加密配置数据"""
        try:
            # 提取敏感字段
            sensitive_data = {
                'telegram': config_data.get('telegram', {})
            }
            
            # 加密敏感数据
            encrypted_data = self.security_manager.encrypt_data(json.dumps(sensitive_data))
            
            # 构建加密配置结构
            encrypted_config = {
                '_encrypted': True,
                '_timestamp': datetime.now().isoformat(),
                'encrypted_data': encrypted_data,
                # 保留非敏感配置
                'scheduler': config_data.get('scheduler'),
                'logging': config_data.get('logging'),
                'security': config_data.get('security'),
                'tasks': []
            }
            
            # 处理任务配置（保留非敏感部分）
            for task in config_data.get('tasks', []):
                safe_task = {k: v for k, v in task.items() 
                           if k not in ['telegram', 'credentials']}
                encrypted_config['tasks'].append(safe_task)
                
            return encrypted_config
            
        except Exception as e:
            raise ValueError(f"配置加密失败: {e}")
            
    def _decrypt_config(self, config_data: Dict) -> Dict:
        """解密配置数据"""
        try:
            encrypted_data = config_data.get('encrypted_data')
            if not encrypted_data:
                raise ValueError("未找到加密数据")
                
            # 解密敏感数据
            decrypted_json = self.security_manager.decrypt_data(encrypted_data)
            sensitive_data = json.loads(decrypted_json)
            
            # 重建完整配置
            full_config = dict(config_data)
            full_config.update(sensitive_data)
            
            # 清理加密相关字段
            full_config.pop('_encrypted', None)
            full_config.pop('_timestamp', None)
            full_config.pop('encrypted_data', None)
            
            return full_config
            
        except Exception as e:
            raise ValueError(f"配置解密失败: {e}")
            
    def _merge_default_config(self, config_data: Dict) -> Dict:
        """合并默认配置"""
        merged = dict(self._default_config)
        
        def deep_merge(default: Dict, user: Dict) -> Dict:
            result = default.copy()
            for key, value in user.items():
                if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                    result[key] = deep_merge(result[key], value)
                else:
                    result[key] = value
            return result
            
        return deep_merge(merged, config_data)
        
    def _apply_env_overrides(self, config_data: Dict) -> Dict:
        """应用环境变量覆盖"""
        # Bot Token环境变量
        bot_token_env = os.getenv('TELEGRAM_BOT_TOKEN')
        if bot_token_env:
            if 'telegram' not in config_data:
                config_data['telegram'] = {}
            config_data['telegram']['bot_token'] = bot_token_env
            
        # 主密码环境变量
        master_password_env = config_data.get('security', {}).get('master_password_env', 'BOT_MASTER_PASSWORD')
        master_password = os.getenv(master_password_env)
        if master_password:
            self.security_manager.set_master_password(master_password)
            
        return config_data
        
    def _validate_config(self, config_data: Dict) -> None:
        """验证配置数据完整性和正确性"""
        # 必需字段检查
        if 'telegram' not in config_data:
            raise ValueError("缺少Telegram配置")
            
        telegram_config = config_data['telegram']
        if not telegram_config.get('bot_token'):
            raise ValueError("缺少Bot Token")
            
        if not telegram_config.get('chat_ids'):
            raise ValueError("缺少目标群组ID")
            
        # Bot Token格式验证
        bot_token = telegram_config['bot_token']
        if not self.security_manager.validate_bot_token(bot_token):
            raise ValueError("Bot Token格式无效")
            
        # Chat ID格式验证
        for chat_id in telegram_config['chat_ids']:
            if not self.security_manager.validate_chat_id(chat_id):
                raise ValueError(f"群组ID格式无效: {chat_id}")
                
        # 任务配置验证
        for i, task in enumerate(config_data.get('tasks', [])):
            if not task.get('name'):
                raise ValueError(f"任务 {i} 缺少名称")
            if not task.get('message', {}).get('source_file'):
                raise ValueError(f"任务 '{task['name']}' 缺少消息文件路径")
                
    def _dict_to_config(self, config_data: Dict) -> AppConfig:
        """将字典转换为配置对象"""
        try:
            # 转换Telegram配置
            telegram_data = config_data['telegram']
            telegram_config = TelegramConfig(**telegram_data)
            
            # 转换调度器配置
            scheduler_data = config_data.get('scheduler', {})
            scheduler_config = SchedulerConfig(**scheduler_data)
            
            # 转换日志配置
            logging_data = config_data.get('logging', {})
            logging_config = LoggingConfig(**logging_data)
            
            # 转换安全配置
            security_data = config_data.get('security', {})
            security_config = SecurityConfig(**security_data)
            
            # 转换任务配置
            tasks = []
            for task_data in config_data.get('tasks', []):
                schedule_data = task_data.get('schedule', {})
                schedule = ScheduleRule(**schedule_data) if schedule_data else None
                
                message_data = task_data.get('message', {})
                message = MessageConfig(**message_data) if message_data else None
                
                task = TaskConfig(
                    name=task_data['name'],
                    description=task_data.get('description', ''),
                    schedule=schedule,
                    message=message,
                    target_chats=task_data.get('target_chats'),
                    enabled=task_data.get('enabled', True)
                )
                tasks.append(task)
                
            return AppConfig(
                telegram=telegram_config,
                scheduler=scheduler_config,
                logging=logging_config,
                security=security_config,
                tasks=tasks
            )
            
        except Exception as e:
            raise ValueError(f"配置格式转换失败: {e}")