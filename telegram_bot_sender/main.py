"""
Telegram Bot Sender - 主程序入口
"""
import asyncio
import logging
import signal
import sys
from pathlib import Path
from typing import Optional
import argparse

# 添加src目录到Python路径
sys.path.insert(0, str(Path(__file__).parent / "src"))

from src.config import ConfigManager, SecurityManager
from src.message import MessageProcessor, MessageQueue, TemplateEngine
from src.scheduler import CronScheduler, TaskManager
from src.bot_sender import TelegramBotSender
from src.rate_limiter import RateLimiter
from src.logger import LogManager, SystemMonitor


class TelegramBotApp:
    """
    Telegram Bot应用主类
    
    负责整合各个模块并提供统一的应用接口
    """
    
    def __init__(self, config_path: str):
        """
        初始化应用
        
        Args:
            config_path: 配置文件路径
        """
        self.config_path = config_path
        
        # 核心组件
        self.security_manager: Optional[SecurityManager] = None
        self.config_manager: Optional[ConfigManager] = None
        self.log_manager: Optional[LogManager] = None
        self.system_monitor: Optional[SystemMonitor] = None
        
        # 业务组件
        self.template_engine: Optional[TemplateEngine] = None
        self.message_processor: Optional[MessageProcessor] = None
        self.message_queue: Optional[MessageQueue] = None
        self.rate_limiter: Optional[RateLimiter] = None
        self.telegram_sender: Optional[TelegramBotSender] = None
        
        # 调度组件
        self.task_manager: Optional[TaskManager] = None
        self.cron_scheduler: Optional[CronScheduler] = None
        
        # 运行状态
        self._running = False
        self._shutdown_event = asyncio.Event()
        
        # 配置信号处理
        self._setup_signal_handlers()
        
    def _setup_signal_handlers(self):
        """设置信号处理器"""
        def signal_handler(signum, frame):
            print(f"\n收到信号 {signum}，正在关闭程序...")
            asyncio.create_task(self.shutdown())
            
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)
        
    async def initialize(self) -> None:
        """初始化所有组件"""
        try:
            print("正在初始化 Telegram Bot Sender...")
            
            # 1. 初始化安全管理器
            self.security_manager = SecurityManager()
            
            # 2. 初始化配置管理器
            self.config_manager = ConfigManager(self.config_path, self.security_manager)
            config = self.config_manager.load_config()
            
            # 3. 初始化日志管理器
            self.log_manager = LogManager(config.logging)
            logger = self.log_manager.get_logger('main')
            logger.info("应用程序启动")
            
            # 4. 初始化系统监控器
            self.system_monitor = SystemMonitor(collect_interval=60)
            await self.system_monitor.start()
            
            # 5. 初始化消息处理组件
            self.template_engine = TemplateEngine()
            self.message_processor = MessageProcessor(self.template_engine)
            
            # 6. 初始化消息队列
            self.message_queue = MessageQueue(
                max_messages_per_second=1.0,  # Telegram限制
                max_queue_size=1000
            )
            
            # 7. 初始化速率限制器
            self.rate_limiter = RateLimiter()
            
            # 8. 初始化Telegram发送器
            self.telegram_sender = TelegramBotSender(config.telegram, self.rate_limiter)
            
            # 9. 设置消息队列回调
            self.message_queue.set_send_callback(self._send_message_callback)
            self.message_queue.set_status_callback(self._message_status_callback)
            
            # 10. 初始化任务管理器
            self.task_manager = TaskManager(self.message_processor, self.message_queue)
            
            # 11. 初始化调度器
            self.cron_scheduler = CronScheduler(config.scheduler, self.task_manager)
            
            # 12. 注册任务
            for task_config in config.tasks:
                self.task_manager.register_task(task_config)
                
                # 添加到调度器
                if task_config.enabled and task_config.schedule:
                    self.cron_scheduler.add_job(task_config.name, task_config.schedule)
                    
            # 13. 启动各个组件
            await self.message_queue.start_worker()
            await self.cron_scheduler.start()
            
            logger.info("所有组件初始化完成")
            
        except Exception as e:
            print(f"初始化失败: {e}")
            raise
            
    async def _send_message_callback(self, message) -> bool:
        """消息发送回调"""
        try:
            start_time = asyncio.get_event_loop().time()
            success = await self.telegram_sender.send_message(message)
            response_time = (asyncio.get_event_loop().time() - start_time) * 1000
            
            # 记录监控数据
            if success:
                self.system_monitor.record_message_sent(response_time)
            else:
                self.system_monitor.record_message_failed()
                
            return success
            
        except Exception as e:
            self.log_manager.get_logger('message').error(f"发送消息异常: {e}")
            self.system_monitor.record_message_failed()
            return False
            
    def _message_status_callback(self, message, old_status) -> None:
        """消息状态变更回调"""
        logger = self.log_manager.get_logger('message')
        logger.debug(f"消息状态变更: {message.id} {old_status.value} -> {message.status.value}")
        
    async def run(self) -> None:
        """运行应用"""
        if self._running:
            return
            
        self._running = True
        logger = self.log_manager.get_logger('main')
        
        try:
            logger.info("Telegram Bot Sender 开始运行")
            
            # 测试连接
            connection_result = await self.telegram_sender.test_connection()
            if connection_result['success']:
                bot_info = connection_result['bot_info']
                logger.info(f"Bot连接成功: {bot_info['name']} (@{bot_info['username']})")
            else:
                logger.error(f"Bot连接失败: {connection_result['error']}")
                raise RuntimeError("Bot连接失败")
                
            # 等待关闭信号
            await self._shutdown_event.wait()
            
        except Exception as e:
            logger.error(f"应用运行异常: {e}")
            raise
        finally:
            self._running = False
            
    async def shutdown(self) -> None:
        """关闭应用"""
        if not self._running:
            return
            
        logger = self.log_manager.get_logger('main')
        logger.info("开始关闭应用程序...")
        
        try:
            # 1. 停止调度器
            if self.cron_scheduler:
                await self.cron_scheduler.shutdown()
                
            # 2. 停止任务管理器
            if self.task_manager:
                await self.task_manager.stop_all_tasks()
                
            # 3. 停止消息队列
            if self.message_queue:
                await self.message_queue.stop_worker()
                
            # 4. 关闭Telegram连接
            if self.telegram_sender:
                await self.telegram_sender.close()
                
            # 5. 停止系统监控
            if self.system_monitor:
                await self.system_monitor.stop()
                
            logger.info("应用程序已安全关闭")
            
        except Exception as e:
            logger.error(f"关闭应用程序时发生异常: {e}")
        finally:
            # 设置关闭事件
            self._shutdown_event.set()
            
    def get_status(self) -> dict:
        """获取应用状态"""
        if not self._running:
            return {'status': 'stopped'}
            
        try:
            return {
                'status': 'running',
                'components': {
                    'config_manager': bool(self.config_manager),
                    'message_queue': bool(self.message_queue),
                    'telegram_sender': bool(self.telegram_sender),
                    'task_manager': bool(self.task_manager),
                    'cron_scheduler': bool(self.cron_scheduler),
                    'system_monitor': bool(self.system_monitor),
                },
                'queue_status': self.message_queue.get_queue_status() if self.message_queue else None,
                'task_status': self.task_manager.get_task_status() if self.task_manager else None,
                'system_status': self.system_monitor.get_current_status() if self.system_monitor else None,
            }
        except Exception as e:
            return {'status': 'error', 'error': str(e)}
            

async def main():
    """主函数"""
    parser = argparse.ArgumentParser(description='Telegram Bot Sender - 自动消息发送程序')
    parser.add_argument('--config', '-c', 
                       default='config/config.yaml',
                       help='配置文件路径 (默认: config/config.yaml)')
    parser.add_argument('--test-config', '-t',
                       action='store_true',
                       help='测试配置文件并退出')
    parser.add_argument('--version', '-v',
                       action='store_true',
                       help='显示版本信息并退出')
    
    args = parser.parse_args()
    
    # 显示版本信息
    if args.version:
        from src import __version__
        print(f"Telegram Bot Sender v{__version__}")
        return 0
        
    # 检查配置文件
    config_path = Path(args.config).resolve()
    if not config_path.exists():
        print(f"错误: 配置文件不存在: {config_path}")
        print(f"请创建配置文件或使用 --config 指定正确的路径")
        return 1
        
    # 测试配置
    if args.test_config:
        try:
            security_manager = SecurityManager()
            config_manager = ConfigManager(str(config_path), security_manager)
            config = config_manager.load_config()
            
            print("✓ 配置文件格式正确")
            print(f"✓ Bot Token: {security_manager.mask_sensitive_data(config.telegram.bot_token)}")
            print(f"✓ 目标群组: {len(config.telegram.chat_ids)} 个")
            print(f"✓ 定时任务: {len(config.tasks)} 个")
            
            return 0
            
        except Exception as e:
            print(f"✗ 配置文件验证失败: {e}")
            return 1
            
    # 启动应用
    app = None
    try:
        app = TelegramBotApp(str(config_path))
        await app.initialize()
        await app.run()
        return 0
        
    except KeyboardInterrupt:
        print("\\n程序被用户中断")
        return 0
        
    except Exception as e:
        print(f"程序异常: {e}")
        return 1
        
    finally:
        if app:
            await app.shutdown()


if __name__ == "__main__":
    # 设置事件循环策略（Windows兼容性）
    if sys.platform.startswith('win'):
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
        
    try:
        exit_code = asyncio.run(main())
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\\n程序被中断")
        sys.exit(0)