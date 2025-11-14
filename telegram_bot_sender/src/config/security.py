"""
安全管理器 - 负责敏感信息的加密解密和安全处理
"""
import os
import base64
from typing import Optional, Dict, Any
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
import hashlib
import secrets


class SecurityManager:
    """
    安全管理器
    
    负责:
    - 敏感信息的AES加密/解密
    - 密钥管理和生成
    - 配置文件权限检查
    - 输入数据验证
    """
    
    def __init__(self, master_password: Optional[str] = None):
        """
        初始化安全管理器
        
        Args:
            master_password: 主密码，用于加密/解密敏感信息
        """
        self.master_password = master_password
        self._cipher_suite: Optional[Fernet] = None
        
    def set_master_password(self, password: str) -> None:
        """设置主密码"""
        self.master_password = password
        self._cipher_suite = None
        
    def _get_cipher_suite(self) -> Fernet:
        """获取或创建加密套件"""
        if self._cipher_suite is None:
            if not self.master_password:
                raise ValueError("需要设置主密码才能进行加密操作")
            
            password = self.master_password.encode()
            salt = hashlib.sha256(password).digest()[:16]
            
            kdf = PBKDF2HMAC(
                algorithm=hashes.SHA256(),
                length=32,
                salt=salt,
                iterations=100000,
            )
            key = base64.urlsafe_b64encode(kdf.derive(password))
            self._cipher_suite = Fernet(key)
            
        return self._cipher_suite
        
    def encrypt_data(self, data: str) -> str:
        """
        加密敏感数据
        
        Args:
            data: 要加密的原始数据
            
        Returns:
            base64编码的加密数据
        """
        try:
            cipher = self._get_cipher_suite()
            encrypted = cipher.encrypt(data.encode())
            return base64.b64encode(encrypted).decode()
        except Exception as e:
            raise ValueError(f"数据加密失败: {e}")
            
    def decrypt_data(self, encrypted_data: str) -> str:
        """
        解密敏感数据
        
        Args:
            encrypted_data: base64编码的加密数据
            
        Returns:
            解密后的原始数据
        """
        try:
            cipher = self._get_cipher_suite()
            encrypted_bytes = base64.b64decode(encrypted_data.encode())
            decrypted = cipher.decrypt(encrypted_bytes)
            return decrypted.decode()
        except Exception as e:
            raise ValueError(f"数据解密失败: {e}")
            
    def generate_secure_token(self, length: int = 32) -> str:
        """
        生成安全随机令牌
        
        Args:
            length: 令牌长度
            
        Returns:
            十六进制格式的随机令牌
        """
        return secrets.token_hex(length)
        
    def validate_bot_token(self, token: str) -> bool:
        """
        验证Telegram Bot Token格式
        
        Args:
            token: Bot令牌
            
        Returns:
            是否为有效格式
        """
        if not token or not isinstance(token, str):
            return False
            
        parts = token.split(':')
        if len(parts) != 2:
            return False
            
        try:
            bot_id = int(parts[0])
            auth_key = parts[1]
            return len(auth_key) >= 35 and bot_id > 0
        except ValueError:
            return False
            
    def validate_chat_id(self, chat_id: Any) -> bool:
        """
        验证Telegram群组ID格式
        
        Args:
            chat_id: 群组或频道ID
            
        Returns:
            是否为有效格式
        """
        try:
            chat_id = int(chat_id)
            return chat_id != 0
        except (ValueError, TypeError):
            return False
            
    def secure_file_permissions(self, file_path: str) -> None:
        """
        设置安全的文件权限
        
        Args:
            file_path: 文件路径
        """
        try:
            import stat
            os.chmod(file_path, stat.S_IRUSR | stat.S_IWUSR)
        except Exception:
            pass
            
    def mask_sensitive_data(self, data: str, mask_char: str = "*") -> str:
        """
        遮蔽敏感数据用于日志显示
        
        Args:
            data: 原始敏感数据
            mask_char: 遮蔽字符
            
        Returns:
            部分遮蔽的数据
        """
        if not data or len(data) < 8:
            return mask_char * 8
            
        show_len = min(4, len(data) // 4)
        return data[:show_len] + mask_char * (len(data) - 2 * show_len) + data[-show_len:]
        
    def hash_data(self, data: str) -> str:
        """
        对数据进行SHA256哈希
        
        Args:
            data: 原始数据
            
        Returns:
            十六进制哈希值
        """
        return hashlib.sha256(data.encode()).hexdigest()