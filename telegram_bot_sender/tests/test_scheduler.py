"""
调度器测试用例
"""
import pytest
import asyncio
from datetime import datetime
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from src.scheduler import CronScheduler, TaskManager
from src.config.config_manager import SchedulerConfig, ScheduleRule, TaskConfig, MessageConfig
from src.message import MessageProcessor, TemplateEngine, MessageQueue


class TestCronScheduler:
    """Cron调度器测试类"""
    
    @pytest.fixture
    def scheduler_config(self):
        """创建调度器配置"""
        return SchedulerConfig(
            enabled=True,
            timezone="Asia/Shanghai",
            max_workers=2
        )
    
    @pytest.fixture
    def task_manager(self):
        """创建任务管理器"""
        template_engine = TemplateEngine()
        message_processor = MessageProcessor(template_engine)
        message_queue = MessageQueue()
        return TaskManager(message_processor, message_queue)
    
    @pytest.fixture
    def cron_scheduler(self, scheduler_config, task_manager):
        """创建Cron调度器"""
        return CronScheduler(scheduler_config, task_manager)
    
    def test_validate_cron_expression(self, cron_scheduler):
        """测试Cron表达式验证"""
        # 有效表达式
        valid_expressions = [
            "0 8 * * *",      # 每天8点
            "0 */2 * * *",    # 每2小时
            "30 9 * * 1",     # 每周一9:30
            "0 0 1 * *",      # 每月1号0点
        ]
        
        for expr in valid_expressions:
            result = cron_scheduler.validate_cron_expression(expr)
            assert result['valid'] is True, f"表达式应该有效: {expr}"
            assert len(result['next_runs']) > 0
        
        # 无效表达式
        invalid_expressions = [
            "invalid",
            "60 8 * * *",     # 分钟超出范围
            "0 25 * * *",     # 小时超出范围
            "0 8 32 * *",     # 日期超出范围
        ]
        
        for expr in invalid_expressions:
            result = cron_scheduler.validate_cron_expression(expr)
            assert result['valid'] is False, f"表达式应该无效: {expr}"
    
    @pytest.mark.asyncio
    async def test_scheduler_start_stop(self, cron_scheduler):
        """测试调度器启动和停止"""
        assert not cron_scheduler.scheduler.running
        
        # 启动调度器
        await cron_scheduler.start()
        assert cron_scheduler.scheduler.running
        
        # 停止调度器
        await cron_scheduler.shutdown()
        assert not cron_scheduler.scheduler.running
    
    def test_add_remove_job(self, cron_scheduler):
        """测试添加和移除任务"""
        schedule_rule = ScheduleRule(
            name="test_rule",
            cron="0 8 * * *",
            enabled=True
        )
        
        # 添加任务
        success = cron_scheduler.add_job("test_task", schedule_rule)
        assert success is True
        
        # 验证任务存在
        job_info = cron_scheduler.get_job_info("test_task")
        assert job_info is not None
        assert job_info['name'] == "Task: test_task"
        
        # 移除任务
        success = cron_scheduler.remove_job("test_task")
        assert success is True
        
        # 验证任务已移除
        job_info = cron_scheduler.get_job_info("test_task")
        assert job_info is None
    
    def test_get_scheduler_stats(self, cron_scheduler):
        """测试获取调度器统计信息"""
        stats = cron_scheduler.get_scheduler_stats()
        
        assert 'running' in stats
        assert 'timezone' in stats
        assert 'max_workers' in stats
        assert 'total_jobs' in stats
        assert stats['max_workers'] == 2


class TestTaskManager:
    """任务管理器测试类"""
    
    @pytest.fixture
    def template_engine(self):
        """创建模板引擎"""
        return TemplateEngine()
    
    @pytest.fixture
    def message_processor(self, template_engine):
        """创建消息处理器"""
        return MessageProcessor(template_engine)
    
    @pytest.fixture
    def message_queue(self):
        """创建消息队列"""
        return MessageQueue(max_messages_per_second=10)
    
    @pytest.fixture
    def task_manager(self, message_processor, message_queue):
        """创建任务管理器"""
        return TaskManager(message_processor, message_queue)
    
    @pytest.fixture
    def test_task_config(self):
        """创建测试任务配置"""
        import tempfile
        
        # 创建临时消息文件
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False, encoding='utf-8') as f:
            f.write("测试消息: {datetime}")
            temp_file = f.name
        
        return TaskConfig(
            name="test_task",
            description="测试任务",
            enabled=True,
            schedule=ScheduleRule(
                name="test_schedule",
                cron="0 8 * * *",
                enabled=True
            ),
            message=MessageConfig(
                source_file=temp_file,
                message_type="text"
            ),
            target_chats=[-1001234567890]
        )
    
    def test_register_task(self, task_manager, test_task_config):
        """测试注册任务"""
        task_manager.register_task(test_task_config)
        
        # 验证任务已注册
        task = task_manager.get_task("test_task")
        assert task is not None
        assert task.name == "test_task"
        assert task.description == "测试任务"
    
    def test_unregister_task(self, task_manager, test_task_config):
        """测试注销任务"""
        # 先注册任务
        task_manager.register_task(test_task_config)
        assert task_manager.get_task("test_task") is not None
        
        # 注销任务
        success = task_manager.unregister_task("test_task")
        assert success is True
        
        # 验证任务已注销
        task = task_manager.get_task("test_task")
        assert task is None
    
    def test_is_task_running(self, task_manager, test_task_config):
        """测试检查任务运行状态"""
        task_manager.register_task(test_task_config)
        
        # 初始状态不在运行
        assert task_manager.is_task_running("test_task") is False
        
        # 不存在的任务
        assert task_manager.is_task_running("nonexistent_task") is False
    
    def test_get_all_tasks(self, task_manager, test_task_config):
        """测试获取所有任务"""
        # 空任务列表
        all_tasks = task_manager.get_all_tasks()
        assert len(all_tasks) == 0
        
        # 注册任务后
        task_manager.register_task(test_task_config)
        all_tasks = task_manager.get_all_tasks()
        assert len(all_tasks) == 1
        assert "test_task" in all_tasks
    
    def test_get_task_status(self, task_manager, test_task_config):
        """测试获取任务状态"""
        # 注册任务
        task_manager.register_task(test_task_config)
        
        status = task_manager.get_task_status()
        assert 'total_tasks' in status
        assert 'enabled_tasks' in status
        assert 'running_tasks' in status
        assert status['total_tasks'] == 1
        assert status['enabled_tasks'] == 1
    
    def test_get_execution_history(self, task_manager):
        """测试获取执行历史"""
        history = task_manager.get_execution_history()
        assert isinstance(history, list)
        assert len(history) == 0  # 初始为空
        
        # 测试限制数量
        history_limited = task_manager.get_execution_history(limit=10)
        assert len(history_limited) <= 10
    
    def test_clear_execution_history(self, task_manager):
        """测试清空执行历史"""
        # 清空所有历史
        cleared = task_manager.clear_execution_history()
        assert cleared == 0  # 初始为空
        
        # 清空特定任务历史
        cleared = task_manager.clear_execution_history("test_task")
        assert cleared == 0