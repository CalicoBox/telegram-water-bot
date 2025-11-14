"""
配置管理模块 - 个人账号版本
支持安全的配置文件管理和验证
"""
import os
import yaml
import logging
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field
from pathlib import Path
from cryptography.fernet import Fernet
import base64


@dataclass
class TelegramConfig:
    """Telegram客户端配置"""
    api_id: int = 0
    api_hash: str = ""
    phone_number: str = ""
    session_name: str = "personal_sender"
    
    # 可选配置
    device_model: str = "PC"
    system_version: str = "Windows 10"
    app_version: str = "1.0.0"
    lang_code: str = "zh"
    
    # 代理配置
    proxy_host: Optional[str] = None
    proxy_port: Optional[int] = None
    proxy_username: Optional[str] = None
    proxy_password: Optional[str] = None


@dataclass  
class SchedulerConfig:
    """调度器配置"""
    enabled: bool = True
    timezone: str = "Asia/Shanghai"
    max_workers: int = 5


@dataclass
class RateLimitConfig:
    """速率限制配置"""
    messages_per_second: float = 0.2  # 5秒一条
    burst_size: int = 3
    chat_limit: float = 0.2  # 每个聊天5秒一条


@dataclass
class LoggingConfig:
    """日志配置"""
    level: str = "INFO"
    file_path: str = "logs/app.log"
    max_size: int = 10485760  # 10MB
    backup_count: int = 5
    format: str = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"


@dataclass
class SecurityConfig:
    """安全配置"""
    encrypt_config: bool = False
    master_password_env: str = "TELEGRAM_MASTER_PASSWORD"
    session_security: bool = True
    allowed_file_extensions: List[str] = field(default_factory=lambda: [
        ".txt", ".json", ".csv", ".md", ".xlsx", ".jpg", ".png", ".mp4", ".pdf"
    ])


@dataclass
class TaskConfig:
    """任务配置"""
    name: str = ""
    description: str = ""
    enabled: bool = True
    
    # 调度配置
    cron: Optional[str] = None
    interval: Optional[int] = None
    
    # 消息配置
    message_file: str = ""
    message_type: str = "text"  # text, photo, document, video, audio
    template_variables: Dict[str, str] = field(default_factory=dict)
    
    # 目标配置
    target_chats: List[str] = field(default_factory=list)  # 支持用户名、群组ID等
    
    
@dataclass
class AppConfig:
    """应用总配置"""
    telegram: TelegramConfig = field(default_factory=TelegramConfig)
    scheduler: SchedulerConfig = field(default_factory=SchedulerConfig)
    rate_limit: RateLimitConfig = field(default_factory=RateLimitConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    security: SecurityConfig = field(default_factory=SecurityConfig)
    tasks: List[TaskConfig] = field(default_factory=list)


class ConfigManager:
    """配置管理器"""
    
    def __init__(self, config_path: str = "config/config.yaml"):
        self.config_path = Path(config_path)
        self.logger = logging.getLogger(__name__)
        self._encryption_key: Optional[bytes] = None
        
    def load_config(self) -> AppConfig:
        """
        加载配置文件
        
        Returns:
            应用配置对象
        """
        try:
            if not self.config_path.exists():
                self.logger.warning(f"配置文件不存在: {self.config_path}")
                return self._create_default_config()
                
            with open(self.config_path, 'r', encoding='utf-8') as f:
                raw_data = yaml.safe_load(f) or {}
                
            # 处理加密配置
            if raw_data.get('security', {}).get('encrypt_config', False):
                raw_data = self._decrypt_config(raw_data)
                
            # 环境变量覆盖
            raw_data = self._apply_env_overrides(raw_data)
            
            # 转换为配置对象
            config = self._parse_config(raw_data)
            
            # 验证配置
            self._validate_config(config)
            
            self.logger.info("配置文件加载成功")
            return config
            
        except Exception as e:
            self.logger.error(f"加载配置文件失败: {e}")
            raise
            
    def save_config(self, config: AppConfig) -> None:
        """
        保存配置文件
        
        Args:
            config: 应用配置对象
        """
        try:
            # 确保目录存在
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            
            # 转换为字典
            config_dict = self._config_to_dict(config)
            
            # 加密敏感信息
            if config.security.encrypt_config:
                config_dict = self._encrypt_config(config_dict)
                
            with open(self.config_path, 'w', encoding='utf-8') as f:
                yaml.dump(config_dict, f, default_flow_style=False, 
                         allow_unicode=True, indent=2)
                         
            self.logger.info(f"配置文件已保存: {self.config_path}")
            
        except Exception as e:
            self.logger.error(f"保存配置文件失败: {e}")
            raise
            
    def _create_default_config(self) -> AppConfig:
        """创建默认配置"""
        self.logger.info("创建默认配置")
        return AppConfig()
        
    def _parse_config(self, raw_data: Dict[str, Any]) -> AppConfig:
        """解析配置数据"""
        telegram_data = raw_data.get('telegram', {})
        telegram = TelegramConfig(
            api_id=telegram_data.get('api_id', 0),
            api_hash=telegram_data.get('api_hash', ''),
            phone_number=telegram_data.get('phone_number', ''),
            session_name=telegram_data.get('session_name', 'personal_sender'),
            device_model=telegram_data.get('device_model', 'PC'),
            system_version=telegram_data.get('system_version', 'Windows 10'),
            app_version=telegram_data.get('app_version', '1.0.0'),
            lang_code=telegram_data.get('lang_code', 'zh'),
            proxy_host=telegram_data.get('proxy_host'),
            proxy_port=telegram_data.get('proxy_port'),
            proxy_username=telegram_data.get('proxy_username'),
            proxy_password=telegram_data.get('proxy_password')
        )
        
        scheduler_data = raw_data.get('scheduler', {})
        scheduler = SchedulerConfig(
            enabled=scheduler_data.get('enabled', True),
            timezone=scheduler_data.get('timezone', 'Asia/Shanghai'),
            max_workers=scheduler_data.get('max_workers', 5)
        )
        
        rate_limit_data = raw_data.get('rate_limit', {})
        rate_limit = RateLimitConfig(
            messages_per_second=rate_limit_data.get('messages_per_second', 0.2),
            burst_size=rate_limit_data.get('burst_size', 3),
            chat_limit=rate_limit_data.get('chat_limit', 0.2)
        )
        
        logging_data = raw_data.get('logging', {})
        logging_config = LoggingConfig(
            level=logging_data.get('level', 'INFO'),
            file_path=logging_data.get('file_path', 'logs/app.log'),
            max_size=logging_data.get('max_size', 10485760),
            backup_count=logging_data.get('backup_count', 5),
            format=logging_data.get('format', '%(asctime)s - %(name)s - %(levelname)s - %(message)s')
        )
        
        security_data = raw_data.get('security', {})
        security = SecurityConfig(
            encrypt_config=security_data.get('encrypt_config', False),
            master_password_env=security_data.get('master_password_env', 'TELEGRAM_MASTER_PASSWORD'),
            session_security=security_data.get('session_security', True),
            allowed_file_extensions=security_data.get('allowed_file_extensions', [
                ".txt", ".json", ".csv", ".md", ".xlsx", ".jpg", ".png", ".mp4", ".pdf"
            ])
        )
        
        # 解析任务列表
        tasks = []
        tasks_data = raw_data.get('tasks', [])
        for task_data in tasks_data:
            task = TaskConfig(
                name=task_data.get('name', ''),
                description=task_data.get('description', ''),
                enabled=task_data.get('enabled', True),
                cron=task_data.get('cron'),
                interval=task_data.get('interval'),
                message_file=task_data.get('message_file', ''),
                message_type=task_data.get('message_type', 'text'),
                template_variables=task_data.get('template_variables', {}),
                target_chats=task_data.get('target_chats', [])
            )
            tasks.append(task)
            
        return AppConfig(
            telegram=telegram,
            scheduler=scheduler,
            rate_limit=rate_limit,
            logging=logging_config,
            security=security,
            tasks=tasks
        )
        
    def _config_to_dict(self, config: AppConfig) -> Dict[str, Any]:
        """配置对象转字典"""
        return {
            'telegram': {
                'api_id': config.telegram.api_id,
                'api_hash': config.telegram.api_hash,
                'phone_number': config.telegram.phone_number,
                'session_name': config.telegram.session_name,
                'device_model': config.telegram.device_model,
                'system_version': config.telegram.system_version,
                'app_version': config.telegram.app_version,
                'lang_code': config.telegram.lang_code,
                'proxy_host': config.telegram.proxy_host,
                'proxy_port': config.telegram.proxy_port,
                'proxy_username': config.telegram.proxy_username,
                'proxy_password': config.telegram.proxy_password
            },
            'scheduler': {
                'enabled': config.scheduler.enabled,
                'timezone': config.scheduler.timezone,
                'max_workers': config.scheduler.max_workers
            },
            'rate_limit': {
                'messages_per_second': config.rate_limit.messages_per_second,
                'burst_size': config.rate_limit.burst_size,
                'chat_limit': config.rate_limit.chat_limit
            },
            'logging': {
                'level': config.logging.level,
                'file_path': config.logging.file_path,
                'max_size': config.logging.max_size,
                'backup_count': config.logging.backup_count,
                'format': config.logging.format
            },
            'security': {
                'encrypt_config': config.security.encrypt_config,
                'master_password_env': config.security.master_password_env,
                'session_security': config.security.session_security,
                'allowed_file_extensions': config.security.allowed_file_extensions
            },
            'tasks': [
                {
                    'name': task.name,
                    'description': task.description,
                    'enabled': task.enabled,
                    'cron': task.cron,
                    'interval': task.interval,
                    'message_file': task.message_file,
                    'message_type': task.message_type,
                    'template_variables': task.template_variables,
                    'target_chats': task.target_chats
                }
                for task in config.tasks
            ]
        }
        
    def _validate_config(self, config: AppConfig) -> None:
        """验证配置"""
        # Telegram配置验证
        if not config.telegram.api_id:
            raise ValueError("api_id 不能为空")
        if not config.telegram.api_hash:
            raise ValueError("api_hash 不能为空")  
        if not config.telegram.phone_number:
            raise ValueError("phone_number 不能为空")
            
        # 验证手机号格式
        phone = config.telegram.phone_number.strip()
        if not phone.startswith('+'):
            raise ValueError("phone_number 必须以 + 开头")
            
        # 验证任务配置
        for task in config.tasks:
            if not task.name:
                raise ValueError("任务名称不能为空")
            if not task.cron and not task.interval:
                raise ValueError(f"任务 {task.name} 必须设置 cron 或 interval")
            if not task.target_chats:
                raise ValueError(f"任务 {task.name} 必须设置目标聊天")
                
    def _apply_env_overrides(self, config_data: Dict[str, Any]) -> Dict[str, Any]:
        """应用环境变量覆盖"""
        env_mappings = {
            'TELEGRAM_API_ID': ['telegram', 'api_id'],
            'TELEGRAM_API_HASH': ['telegram', 'api_hash'],
            'TELEGRAM_PHONE': ['telegram', 'phone_number'],
            'LOG_LEVEL': ['logging', 'level']
        }
        
        for env_key, path in env_mappings.items():
            value = os.getenv(env_key)
            if value:
                # 设置嵌套字典值
                current = config_data
                for key in path[:-1]:
                    current = current.setdefault(key, {})
                    
                # 类型转换
                if env_key == 'TELEGRAM_API_ID':
                    value = int(value)
                    
                current[path[-1]] = value
                
        return config_data
        
    def _get_encryption_key(self) -> bytes:
        """获取加密密钥"""
        if self._encryption_key:
            return self._encryption_key
            
        password = os.getenv('TELEGRAM_MASTER_PASSWORD')
        if not password:
            raise ValueError("需要设置环境变量 TELEGRAM_MASTER_PASSWORD")
            
        # 使用密码派生密钥
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
        
        salt = b'telegram_personal_sender'  # 固定盐值
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=100000,
        )
        
        self._encryption_key = base64.urlsafe_b64encode(kdf.derive(password.encode()))
        return self._encryption_key
        
    def _encrypt_config(self, config_data: Dict[str, Any]) -> Dict[str, Any]:
        """加密配置中的敏感信息"""
        key = self._get_encryption_key()
        f = Fernet(key)
        
        # 需要加密的字段
        sensitive_fields = [
            ['telegram', 'api_hash'],
            ['telegram', 'phone_number'],
            ['telegram', 'proxy_password']
        ]
        
        for field_path in sensitive_fields:
            current = config_data
            for key_name in field_path[:-1]:
                if key_name in current and current[key_name]:
                    current = current[key_name]
                else:
                    break
            else:
                final_key = field_path[-1]
                if final_key in current and current[final_key]:
                    value = str(current[final_key])
                    encrypted = f.encrypt(value.encode())
                    current[final_key] = base64.b64encode(encrypted).decode()
                    
        return config_data
        
    def _decrypt_config(self, config_data: Dict[str, Any]) -> Dict[str, Any]:
        """解密配置中的敏感信息"""
        key = self._get_encryption_key()
        f = Fernet(key)
        
        # 需要解密的字段
        sensitive_fields = [
            ['telegram', 'api_hash'],
            ['telegram', 'phone_number'], 
            ['telegram', 'proxy_password']
        ]
        
        for field_path in sensitive_fields:
            current = config_data
            for key_name in field_path[:-1]:
                if key_name in current and current[key_name]:
                    current = current[key_name]
                else:
                    break
            else:
                final_key = field_path[-1]
                if final_key in current and current[final_key]:
                    try:
                        encrypted_data = base64.b64decode(current[final_key])
                        decrypted = f.decrypt(encrypted_data)
                        current[final_key] = decrypted.decode()
                    except Exception:
                        # 如果解密失败，可能是未加密的值
                        pass
                        
        return config_data