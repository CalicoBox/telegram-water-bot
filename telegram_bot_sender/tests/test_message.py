"""
消息处理器测试用例
"""
import pytest
import tempfile
import json
import csv
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from src.message import MessageProcessor, TemplateEngine


class TestTemplateEngine:
    """模板引擎测试类"""
    
    @pytest.fixture
    def template_engine(self):
        """创建模板引擎实例"""
        return TemplateEngine()
    
    def test_render_simple_template(self, template_engine):
        """测试简单模板渲染"""
        template = "Hello {name}!"
        variables = {'name': 'World'}
        result = template_engine.render(template, variables)
        assert result == "Hello World!"
    
    def test_render_datetime_variables(self, template_engine):
        """测试时间变量"""
        template = "Current time: {datetime:%Y-%m-%d}"
        result = template_engine.render(template)
        
        # 检查格式是否正确
        import re
        pattern = r'Current time: \d{4}-\d{2}-\d{2}'
        assert re.match(pattern, result)
    
    def test_render_random_variables(self, template_engine):
        """测试随机变量"""
        template = "Random number: {random_int:1:100}"
        result = template_engine.render(template)
        
        # 提取随机数
        number = int(result.split(': ')[1])
        assert 1 <= number <= 100
    
    def test_render_custom_variables(self, template_engine):
        """测试自定义变量"""
        template = "User: {user}, Age: {age}"
        variables = {'user': 'Alice', 'age': 25}
        result = template_engine.render(template, variables)
        assert result == "User: Alice, Age: 25"
    
    def test_validate_template(self, template_engine):
        """测试模板验证"""
        # 有效模板
        valid_template = "Hello {name}, today is {date}"
        result = template_engine.validate_template(valid_template)
        assert result['is_valid'] is True
        assert 'name' in result['variables']
        assert 'date' in result['variables']
        
        # 空模板
        empty_result = template_engine.validate_template("")
        assert empty_result['is_valid'] is True
        assert len(empty_result['variables']) == 0


class TestMessageProcessor:
    """消息处理器测试类"""
    
    @pytest.fixture
    def message_processor(self):
        """创建消息处理器实例"""
        template_engine = TemplateEngine()
        return MessageProcessor(template_engine)
    
    @pytest.fixture
    def temp_text_file(self):
        """创建临时文本文件"""
        content = """# 测试消息

这是一条测试消息，包含变量: {datetime}

**重要通知**: 系统将于 {date:%Y-%m-%d} 进行维护"""
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False, encoding='utf-8') as f:
            f.write(content)
            return f.name
    
    @pytest.fixture
    def temp_json_file(self):
        """创建临时JSON文件"""
        messages = [
            {
                'content': '第一条消息: {random_int:1:10}',
                'message_type': 'text',
                'parse_mode': 'Markdown'
            },
            {
                'content': '第二条消息: {uuid}',
                'message_type': 'text'
            }
        ]
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False, encoding='utf-8') as f:
            json.dump(messages, f, ensure_ascii=False)
            return f.name
    
    @pytest.fixture
    def temp_csv_file(self):
        """创建临时CSV文件"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False, encoding='utf-8', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['content', 'message_type', 'priority'])
            writer.writerow(['第一条CSV消息: {datetime:%H:%M}', 'text', '1'])
            writer.writerow(['第二条CSV消息: {random_str:5}', 'text', '2'])
            return f.name
    
    @pytest.mark.asyncio
    async def test_process_text_file(self, message_processor, temp_text_file):
        """测试处理文本文件"""
        messages = await message_processor.process_message_file(
            temp_text_file,
            message_type="text"
        )
        
        assert len(messages) > 0
        assert messages[0].message_type == 'text'
        assert '测试消息' in messages[0].content
    
    @pytest.mark.asyncio
    async def test_process_json_file(self, message_processor, temp_json_file):
        """测试处理JSON文件"""
        messages = await message_processor.process_message_file(
            temp_json_file,
            message_type="auto"
        )
        
        assert len(messages) == 2
        assert '第一条消息' in messages[0].content
        assert '第二条消息' in messages[1].content
    
    @pytest.mark.asyncio
    async def test_process_csv_file(self, message_processor, temp_csv_file):
        """测试处理CSV文件"""
        messages = await message_processor.process_message_file(
            temp_csv_file,
            message_type="auto"
        )
        
        assert len(messages) == 2
        assert '第一条CSV消息' in messages[0].content
        assert '第二条CSV消息' in messages[1].content
    
    @pytest.mark.asyncio
    async def test_process_nonexistent_file(self, message_processor):
        """测试处理不存在的文件"""
        with pytest.raises(FileNotFoundError):
            await message_processor.process_message_file("nonexistent.txt")
    
    @pytest.mark.asyncio
    async def test_template_variable_replacement(self, message_processor, temp_text_file):
        """测试模板变量替换"""
        variables = {'custom_var': 'TEST_VALUE'}
        messages = await message_processor.process_message_file(
            temp_text_file,
            template_variables=variables
        )
        
        # 检查时间变量是否被替换
        import re
        datetime_pattern = r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}'
        assert re.search(datetime_pattern, messages[0].content)
    
    def test_clear_cache(self, message_processor):
        """测试清空缓存"""
        # 添加一些缓存数据
        message_processor._file_cache['test'] = "test_data"
        assert len(message_processor._file_cache) > 0
        
        # 清空缓存
        message_processor.clear_cache()
        assert len(message_processor._file_cache) == 0
    
    def test_get_cache_info(self, message_processor):
        """测试获取缓存信息"""
        cache_info = message_processor.get_cache_info()
        assert 'cached_files' in cache_info
        assert 'files' in cache_info
        assert isinstance(cache_info['cached_files'], int)