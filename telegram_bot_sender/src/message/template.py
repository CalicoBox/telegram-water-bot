"""
模板引擎 - 负责消息模板的解析和变量替换
"""
import re
import random
import string
from typing import Dict, Any, Optional, Union, Callable
from datetime import datetime, timezone
from pathlib import Path
import json
import uuid


class TemplateEngine:
    """
    消息模板引擎
    
    支持的变量类型:
    - 时间变量: {datetime}, {date}, {time}, {timestamp}
    - 随机变量: {random_int}, {random_str}, {uuid}
    - 自定义变量: 用户定义的任意变量
    - 函数变量: {func:function_name}
    """
    
    def __init__(self):
        """初始化模板引擎"""
        self._custom_variables: Dict[str, Any] = {}
        self._custom_functions: Dict[str, Callable] = {}
        self._variable_pattern = re.compile(r'\{([^}]+)\}')
        
        # 注册内置变量处理器
        self._builtin_handlers = {
            'datetime': self._get_datetime,
            'date': self._get_date,
            'time': self._get_time,
            'timestamp': self._get_timestamp,
            'random_int': self._get_random_int,
            'random_str': self._get_random_str,
            'uuid': self._get_uuid,
            'uuid4': self._get_uuid4,
        }
        
    def render(self, template: str, variables: Optional[Dict[str, Any]] = None) -> str:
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
            
        # 合并变量
        all_variables = dict(self._custom_variables)
        if variables:
            all_variables.update(variables)
            
        # 查找所有变量占位符
        def replace_variable(match):
            var_expr = match.group(1)
            return self._resolve_variable(var_expr, all_variables)
            
        try:
            result = self._variable_pattern.sub(replace_variable, template)
            return result
        except Exception as e:
            raise ValueError(f"模板渲染失败: {e}")
            
    def set_variable(self, name: str, value: Any) -> None:
        """
        设置自定义变量
        
        Args:
            name: 变量名
            value: 变量值
        """
        self._custom_variables[name] = value
        
    def set_variables(self, variables: Dict[str, Any]) -> None:
        """
        批量设置自定义变量
        
        Args:
            variables: 变量字典
        """
        self._custom_variables.update(variables)
        
    def register_function(self, name: str, func: Callable) -> None:
        """
        注册自定义函数
        
        Args:
            name: 函数名
            func: 函数对象
        """
        self._custom_functions[name] = func
        
    def _resolve_variable(self, var_expr: str, variables: Dict[str, Any]) -> str:
        """
        解析变量表达式
        
        Args:
            var_expr: 变量表达式
            variables: 变量字典
            
        Returns:
            变量值的字符串表示
        """
        # 处理函数调用 func:function_name 或 func:function_name:arg1:arg2
        if var_expr.startswith('func:'):
            return self._resolve_function(var_expr, variables)
            
        # 处理带参数的内置变量 var_name:arg1:arg2
        parts = var_expr.split(':')
        var_name = parts[0]
        args = parts[1:] if len(parts) > 1 else []
        
        # 检查内置变量
        if var_name in self._builtin_handlers:
            handler = self._builtin_handlers[var_name]
            try:
                return str(handler(*args))
            except Exception as e:
                return f"{{ERROR:{e}}}"
                
        # 检查自定义变量
        if var_name in variables:
            value = variables[var_name]
            return self._format_value(value, args)
            
        # 检查全局自定义变量
        if var_name in self._custom_variables:
            value = self._custom_variables[var_name]
            return self._format_value(value, args)
            
        # 变量未找到
        return f"{{{var_expr}}}"
        
    def _resolve_function(self, func_expr: str, variables: Dict[str, Any]) -> str:
        """
        解析函数调用表达式
        
        Args:
            func_expr: 函数表达式 func:name:arg1:arg2
            variables: 变量字典
            
        Returns:
            函数返回值的字符串表示
        """
        parts = func_expr.split(':')
        if len(parts) < 2:
            return f"{{{func_expr}}}"
            
        func_name = parts[1]
        args = parts[2:] if len(parts) > 2 else []
        
        # 处理参数中的变量引用
        processed_args = []
        for arg in args:
            if arg.startswith('$'):
                # 变量引用 $var_name
                var_name = arg[1:]
                if var_name in variables:
                    processed_args.append(variables[var_name])
                elif var_name in self._custom_variables:
                    processed_args.append(self._custom_variables[var_name])
                else:
                    processed_args.append(arg)
            else:
                processed_args.append(arg)
                
        if func_name in self._custom_functions:
            try:
                func = self._custom_functions[func_name]
                result = func(*processed_args)
                return str(result)
            except Exception as e:
                return f"{{FUNC_ERROR:{e}}}"
                
        return f"{{{func_expr}}}"
        
    def _format_value(self, value: Any, format_args: list) -> str:
        """
        格式化变量值
        
        Args:
            value: 原始值
            format_args: 格式化参数
            
        Returns:
            格式化后的字符串
        """
        if not format_args:
            return str(value)
            
        format_type = format_args[0].lower()
        
        try:
            if format_type == 'upper':
                return str(value).upper()
            elif format_type == 'lower':
                return str(value).lower()
            elif format_type == 'title':
                return str(value).title()
            elif format_type == 'json':
                return json.dumps(value, ensure_ascii=False)
            elif format_type == 'len':
                return str(len(value))
            elif format_type.startswith('slice'):
                # slice:start:end
                if len(format_args) >= 3:
                    start = int(format_args[1])
                    end = int(format_args[2])
                    return str(value)[start:end]
                elif len(format_args) >= 2:
                    start = int(format_args[1])
                    return str(value)[start:]
            elif format_type.startswith('pad'):
                # pad:width:char
                width = int(format_args[1]) if len(format_args) > 1 else 10
                char = format_args[2] if len(format_args) > 2 else ' '
                return str(value).ljust(width, char)
                
        except Exception:
            pass
            
        return str(value)
        
    def _get_datetime(self, format_str: str = "%Y-%m-%d %H:%M:%S") -> str:
        """获取当前日期时间"""
        return datetime.now().strftime(format_str)
        
    def _get_date(self, format_str: str = "%Y-%m-%d") -> str:
        """获取当前日期"""
        return datetime.now().strftime(format_str)
        
    def _get_time(self, format_str: str = "%H:%M:%S") -> str:
        """获取当前时间"""
        return datetime.now().strftime(format_str)
        
    def _get_timestamp(self, unit: str = "s") -> str:
        """获取时间戳"""
        now = datetime.now()
        if unit == "ms":
            return str(int(now.timestamp() * 1000))
        else:
            return str(int(now.timestamp()))
            
    def _get_random_int(self, min_val: str = "1", max_val: str = "100") -> str:
        """生成随机整数"""
        try:
            min_val = int(min_val)
            max_val = int(max_val)
            return str(random.randint(min_val, max_val))
        except ValueError:
            return str(random.randint(1, 100))
            
    def _get_random_str(self, length: str = "8", chars: str = "letters") -> str:
        """生成随机字符串"""
        try:
            length = int(length)
        except ValueError:
            length = 8
            
        if chars == "digits":
            char_set = string.digits
        elif chars == "letters":
            char_set = string.ascii_letters
        elif chars == "all":
            char_set = string.ascii_letters + string.digits
        elif chars == "alnum":
            char_set = string.ascii_letters + string.digits
        else:
            char_set = chars
            
        return ''.join(random.choice(char_set) for _ in range(length))
        
    def _get_uuid(self) -> str:
        """生成UUID"""
        return str(uuid.uuid4())
        
    def _get_uuid4(self) -> str:
        """生成UUID4"""
        return str(uuid.uuid4())
        
    def validate_template(self, template: str) -> Dict[str, Any]:
        """
        验证模板语法
        
        Args:
            template: 模板字符串
            
        Returns:
            验证结果字典，包含 is_valid, errors, variables
        """
        result = {
            'is_valid': True,
            'errors': [],
            'variables': []
        }
        
        if not template:
            return result
            
        # 查找所有变量
        matches = self._variable_pattern.findall(template)
        
        for var_expr in matches:
            result['variables'].append(var_expr)
            
            # 检查变量语法
            if ':' in var_expr:
                parts = var_expr.split(':')
                var_name = parts[0]
                
                # 检查函数调用语法
                if var_name == 'func':
                    if len(parts) < 2:
                        result['errors'].append(f"函数调用语法错误: {var_expr}")
                        result['is_valid'] = False
                        
        return result