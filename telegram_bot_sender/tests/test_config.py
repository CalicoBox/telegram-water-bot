"""
配置管理器测试用例
"""
import pytest
import tempfile
import yaml
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from src.config import ConfigManager, SecurityManager


class TestConfigManager:
    """配置管理器测试类"""
    
    @pytest.fixture
    def temp_config_file(self):
        """创建临时配置文件"""
        config_data = {
            'telegram': {
                'bot_token': '123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11',
                'chat_ids': [-1001234567890, '@test_channel']
            },
            'scheduler': {
                'enabled': True,
                'timezone': 'Asia/Shanghai'
            },
            'tasks': [
                {
                    'name': 'test_task',
                    'description': 'Test task',
                    'enabled': True,
                    'schedule': {
                        'cron': '0 8 * * *',
                        'enabled': True
                    },
                    'message': {
                        'source_file': 'test.txt',
                        'message_type': 'text'
                    }
                }
            ]
        }
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            yaml.dump(config_data, f)
            return f.name
    
    @pytest.fixture
    def config_manager(self, temp_config_file):
        """创建配置管理器实例"""
        security_manager = SecurityManager()
        return ConfigManager(temp_config_file, security_manager)
    
    def test_load_config_success(self, config_manager):
        """测试成功加载配置"""
        config = config_manager.load_config()
        
        assert config.telegram.bot_token == '123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11'
        assert -1001234567890 in config.telegram.chat_ids
        assert '@test_channel' in config.telegram.chat_ids
        assert config.scheduler.enabled is True
        assert len(config.tasks) == 1
        assert config.tasks[0].name == 'test_task'
    
    def test_validate_bot_token(self, config_manager):
        """测试Bot Token验证"""
        security_manager = config_manager.security_manager
        
        # 有效Token
        valid_token = '123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11'
        assert security_manager.validate_bot_token(valid_token) is True
        
        # 无效Token
        invalid_tokens = [
            '',
            'invalid',
            '123456',
            'ABC-DEF1234ghIkl-zyx57W2v1u123ew11',
            '123456:short'
        ]
        
        for token in invalid_tokens:
            assert security_manager.validate_bot_token(token) is False
    
    def test_validate_chat_id(self, config_manager):
        """测试群组ID验证"""
        security_manager = config_manager.security_manager
        
        # 有效群组ID
        valid_ids = [-1001234567890, -123456789, 123456789]
        for chat_id in valid_ids:
            assert security_manager.validate_chat_id(chat_id) is True
        
        # 无效群组ID
        invalid_ids = [0, 'invalid', None, '']
        for chat_id in invalid_ids:
            assert security_manager.validate_chat_id(chat_id) is False
    
    def test_config_file_not_found(self):
        """测试配置文件不存在的情况"""
        security_manager = SecurityManager()
        config_manager = ConfigManager('nonexistent.yaml', security_manager)
        
        with pytest.raises(FileNotFoundError):
            config_manager.load_config()
    
    def test_mask_sensitive_data(self, config_manager):
        """测试敏感数据遮蔽"""
        security_manager = config_manager.security_manager
        
        token = '123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11'
        masked = security_manager.mask_sensitive_data(token)
        
        assert masked.startswith('1234')
        assert masked.endswith('ew11')
        assert '****' in masked
        assert len(masked) == len(token)