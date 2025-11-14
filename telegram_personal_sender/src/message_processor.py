"""
消息模板引擎和处理器
"""
import re
import json
import csv
import logging
from typing import Dict, List, Any, Optional, Union
from pathlib import Path
from datetime import datetime
import uuid
import random
import pandas as pd


class TemplateEngine:
    """
    模板引擎 - 支持变量替换
    
    支持的变量类型:
    - {datetime} - 当前时间
    - {date} - 当前日期  
    - {time} - 当前时间
    - {random_int:min:max} - 随机整数
    - {random_choice:option1,option2,option3} - 随机选择
    - {uuid} - UUID
    - {custom_var} - 自定义变量
    """
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        
    def render(self, template: str, variables: Optional[Dict[str, str]] = None) -> str:
        """
        渲染模板
        
        Args:
            template: 模板字符串
            variables: 自定义变量字典
            
        Returns:
            渲染后的字符串
        """
        if not template:
            return ""
            
        variables = variables or {}
        result = template
        
        try:
            # 处理内置变量
            result = self._process_builtin_variables(result)
            
            # 处理自定义变量
            result = self._process_custom_variables(result, variables)
            
            return result
            
        except Exception as e:
            self.logger.error(f"模板渲染失败: {e}")
            return template
            
    def _process_builtin_variables(self, text: str) -> str:
        """处理内置变量"""
        now = datetime.now()
        
        # 基础时间变量
        replacements = {
            '{datetime}': now.strftime('%Y-%m-%d %H:%M:%S'),
            '{date}': now.strftime('%Y-%m-%d'),
            '{time}': now.strftime('%H:%M:%S'),
            '{year}': str(now.year),
            '{month}': str(now.month),
            '{day}': str(now.day),
            '{hour}': str(now.hour),
            '{minute}': str(now.minute),
            '{second}': str(now.second),
            '{uuid}': str(uuid.uuid4()),
            '{timestamp}': str(int(now.timestamp())),
        }
        
        for placeholder, value in replacements.items():
            text = text.replace(placeholder, value)
            
        # 处理随机整数
        text = self._process_random_int(text)
        
        # 处理随机选择
        text = self._process_random_choice(text)
        
        # 处理日期格式化
        text = self._process_date_format(text, now)
        
        return text
        
    def _process_random_int(self, text: str) -> str:
        """处理随机整数变量"""
        pattern = r'\{random_int:(\d+):(\d+)\}'
        
        def replace_func(match):
            min_val = int(match.group(1))
            max_val = int(match.group(2))
            return str(random.randint(min_val, max_val))
            
        return re.sub(pattern, replace_func, text)
        
    def _process_random_choice(self, text: str) -> str:
        """处理随机选择变量"""
        pattern = r'\{random_choice:([^}]+)\}'
        
        def replace_func(match):
            choices = match.group(1).split(',')
            choices = [choice.strip() for choice in choices]
            return random.choice(choices)
            
        return re.sub(pattern, replace_func, text)
        
    def _process_date_format(self, text: str, dt: datetime) -> str:
        """处理日期格式化"""
        pattern = r'\{date:([^}]+)\}'
        
        def replace_func(match):
            format_str = match.group(1)
            try:
                return dt.strftime(format_str)
            except ValueError:
                return match.group(0)  # 返回原始字符串
                
        return re.sub(pattern, replace_func, text)
        
    def _process_custom_variables(self, text: str, variables: Dict[str, str]) -> str:
        """处理自定义变量"""
        for key, value in variables.items():
            placeholder = f"{{{key}}}"
            text = text.replace(placeholder, str(value))
            
        return text


class MessageProcessor:
    """
    消息处理器 - 从文件加载消息内容
    
    支持的文件格式:
    - .txt - 纯文本
    - .json - JSON格式
    - .csv - CSV格式
    - .xlsx - Excel格式
    """
    
    def __init__(self):
        self.template_engine = TemplateEngine()
        self.logger = logging.getLogger(__name__)
        
    async def load_messages(self, file_path: str, 
                           template_variables: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
        """
        从文件加载消息
        
        Args:
            file_path: 文件路径
            template_variables: 模板变量
            
        Returns:
            消息列表
        """
        try:
            file_path = Path(file_path)
            
            if not file_path.exists():
                self.logger.error(f"消息文件不存在: {file_path}")
                return []
                
            # 根据文件扩展名选择处理方法
            suffix = file_path.suffix.lower()
            
            if suffix == '.txt':
                return await self._load_text_file(file_path, template_variables)
            elif suffix == '.json':
                return await self._load_json_file(file_path, template_variables)
            elif suffix == '.csv':
                return await self._load_csv_file(file_path, template_variables)
            elif suffix in ['.xlsx', '.xls']:
                return await self._load_excel_file(file_path, template_variables)
            else:
                self.logger.warning(f"不支持的文件格式: {suffix}")
                return []
                
        except Exception as e:
            self.logger.error(f"加载消息文件失败: {e}")
            return []
            
    async def _load_text_file(self, file_path: Path, 
                             template_variables: Optional[Dict[str, str]]) -> List[Dict[str, Any]]:
        """加载文本文件"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read().strip()
                
            if not content:
                return []
                
            # 渲染模板
            rendered_content = self.template_engine.render(content, template_variables)
            
            return [{
                'type': 'text',
                'content': rendered_content,
                'file_path': None
            }]
            
        except Exception as e:
            self.logger.error(f"读取文本文件失败: {e}")
            return []
            
    async def _load_json_file(self, file_path: Path, 
                             template_variables: Optional[Dict[str, str]]) -> List[Dict[str, Any]]:
        """加载JSON文件"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                
            messages = []
            
            # 如果是单个消息对象
            if isinstance(data, dict):
                message = self._process_json_message(data, template_variables)
                if message:
                    messages.append(message)
                    
            # 如果是消息数组
            elif isinstance(data, list):
                for item in data:
                    if isinstance(item, dict):
                        message = self._process_json_message(item, template_variables)
                        if message:
                            messages.append(message)
                            
            return messages
            
        except Exception as e:
            self.logger.error(f"读取JSON文件失败: {e}")
            return []
            
    def _process_json_message(self, data: Dict[str, Any], 
                             template_variables: Optional[Dict[str, str]]) -> Optional[Dict[str, Any]]:
        """处理单个JSON消息"""
        try:
            message_type = data.get('type', 'text')
            content = data.get('content', '')
            file_path = data.get('file_path')
            
            # 渲染模板
            if content:
                content = self.template_engine.render(content, template_variables)
                
            return {
                'type': message_type,
                'content': content,
                'file_path': file_path,
                'parse_mode': data.get('parse_mode'),
                'reply_to_message_id': data.get('reply_to_message_id')
            }
            
        except Exception as e:
            self.logger.error(f"处理JSON消息失败: {e}")
            return None
            
    async def _load_csv_file(self, file_path: Path, 
                            template_variables: Optional[Dict[str, str]]) -> List[Dict[str, Any]]:
        """加载CSV文件"""
        try:
            messages = []
            
            with open(file_path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                
                for row in reader:
                    message_type = row.get('type', 'text')
                    content = row.get('content', '')
                    file_path_col = row.get('file_path')
                    
                    # 渲染模板
                    if content:
                        # 合并行数据作为模板变量
                        row_variables = {**template_variables, **row} if template_variables else row
                        content = self.template_engine.render(content, row_variables)
                        
                    messages.append({
                        'type': message_type,
                        'content': content,
                        'file_path': file_path_col,
                        'parse_mode': row.get('parse_mode'),
                        'reply_to_message_id': row.get('reply_to_message_id')
                    })
                    
            return messages
            
        except Exception as e:
            self.logger.error(f"读取CSV文件失败: {e}")
            return []
            
    async def _load_excel_file(self, file_path: Path, 
                              template_variables: Optional[Dict[str, str]]) -> List[Dict[str, Any]]:
        """加载Excel文件"""
        try:
            df = pd.read_excel(file_path)
            messages = []
            
            for _, row in df.iterrows():
                message_type = row.get('type', 'text')
                content = str(row.get('content', ''))
                file_path_col = row.get('file_path')
                
                # 渲染模板
                if content and content != 'nan':
                    # 合并行数据作为模板变量
                    row_dict = row.to_dict()
                    row_variables = {**template_variables, **row_dict} if template_variables else row_dict
                    content = self.template_engine.render(content, row_variables)
                    
                messages.append({
                    'type': message_type,
                    'content': content,
                    'file_path': file_path_col if pd.notna(file_path_col) else None,
                    'parse_mode': row.get('parse_mode') if pd.notna(row.get('parse_mode')) else None,
                    'reply_to_message_id': row.get('reply_to_message_id') if pd.notna(row.get('reply_to_message_id')) else None
                })
                
            return messages
            
        except Exception as e:
            self.logger.error(f"读取Excel文件失败: {e}")
            return []
            
    def validate_message(self, message: Dict[str, Any]) -> bool:
        """
        验证消息格式
        
        Args:
            message: 消息字典
            
        Returns:
            是否有效
        """
        try:
            # 检查必需字段
            if 'type' not in message:
                return False
                
            message_type = message['type']
            
            # 文本消息需要content
            if message_type == 'text' and not message.get('content'):
                return False
                
            # 文件消息需要file_path
            if message_type in ['photo', 'document', 'video', 'audio']:
                file_path = message.get('file_path')
                if not file_path or not Path(file_path).exists():
                    return False
                    
            return True
            
        except Exception:
            return False