"""
Telegram Personal Sender - 主程序
基于个人账号的自动消息发送系统
"""
import asyncio
import signal
import sys
import argparse
from pathlib import Path
from typing import Optional

# 添加src目录到路径
sys.path.insert(0, str(Path(__file__).parent / "src"))

from config_manager import ConfigManager, AppConfig
from personal_sender import PersonalSender
from message_processor import MessageProcessor
from scheduler import TaskScheduler
from log_manager import LogManager


class TelegramPersonalSenderApp:
    """主应用类"""
    
    def __init__(self, config_path: str = "config/config.yaml"):
        self.config_path = config_path
        self.config: Optional[AppConfig] = None
        
        # 核心组件
        self.config_manager: Optional[ConfigManager] = None
        self.log_manager: Optional[LogManager] = None
        self.sender: Optional[PersonalSender] = None
        self.message_processor: Optional[MessageProcessor] = None
        self.scheduler: Optional[TaskScheduler] = None
        
        # 运行状态
        self.is_running = False
        self.logger = None
        
    async def initialize(self) -> bool:
        """
        初始化应用
        
        Returns:
            是否初始化成功
        """
        try:
            # 加载配置
            self.config_manager = ConfigManager(self.config_path)
            self.config = self.config_manager.load_config()
            
            # 初始化日志
            self.log_manager = LogManager(self.config.logging)
            self.logger = self.log_manager.get_logger(__name__)
            
            self.logger.info("=== Telegram Personal Sender 启动 ===")
            
            # 初始化消息处理器
            self.message_processor = MessageProcessor()
            
            # 初始化发送器
            self.sender = PersonalSender(
                self.config.telegram,
                self.config.rate_limit
            )
            
            # 连接到Telegram
            connected = await self.sender.connect()
            if not connected:
                self.logger.error("连接Telegram失败")
                return False
                
            # 初始化调度器
            self.scheduler = TaskScheduler(
                self.config.scheduler,
                self.sender,
                self.message_processor
            )
            
            # 添加配置的任务
            for task_config in self.config.tasks:
                if task_config.enabled:
                    try:
                        task_id = self.scheduler.add_task(task_config)
                        self.logger.info(f"已添加任务: {task_config.name} ({task_id})")
                    except Exception as e:
                        self.logger.error(f"添加任务失败 {task_config.name}: {e}")
                        
            # 启动调度器
            scheduler_started = await self.scheduler.start()
            if scheduler_started:
                self.logger.info("任务调度器已启动")
            else:
                self.logger.warning("任务调度器启动失败或已禁用")
                
            self.logger.info("应用初始化完成")
            return True
            
        except Exception as e:
            if self.logger:
                self.logger.error(f"应用初始化失败: {e}")
            else:
                print(f"应用初始化失败: {e}")
            return False
            
    async def run(self) -> None:
        """运行应用"""
        try:
            self.is_running = True
            
            # 显示应用信息
            await self._show_app_info()
            
            # 主循环
            while self.is_running:
                await asyncio.sleep(1)
                
        except KeyboardInterrupt:
            self.logger.info("收到中断信号，正在停止...")
        except Exception as e:
            self.logger.error(f"应用运行异常: {e}")
        finally:
            await self.shutdown()
            
    async def shutdown(self) -> None:
        """关闭应用"""
        try:
            self.is_running = False
            self.logger.info("正在关闭应用...")
            
            # 停止调度器
            if self.scheduler:
                await self.scheduler.stop()
                
            # 断开Telegram连接
            if self.sender:
                await self.sender.disconnect()
                
            self.logger.info("应用已关闭")
            
        except Exception as e:
            if self.logger:
                self.logger.error(f"关闭应用时出错: {e}")
                
    async def _show_app_info(self) -> None:
        """显示应用信息"""
        try:
            # 用户信息
            user_info = self.sender.get_user_info()
            if user_info:
                self.logger.info(
                    f"当前用户: {user_info['first_name']} "
                    f"(@{user_info.get('username', 'N/A')}) - "
                    f"ID: {user_info['id']}"
                )
                
            # 任务信息
            tasks_status = self.scheduler.get_all_tasks_status()
            enabled_tasks = [t for t in tasks_status if t['enabled']]
            
            self.logger.info(f"已配置任务: {len(tasks_status)} 个")
            self.logger.info(f"已启用任务: {len(enabled_tasks)} 个")
            
            for task in enabled_tasks:
                next_run = task['next_run']
                if next_run:
                    self.logger.info(f"  - {task['name']}: 下次运行 {next_run}")
                else:
                    self.logger.info(f"  - {task['name']}: 手动触发")
                    
            # 速率限制信息
            self.logger.info(
                f"发送频率: {1/self.config.rate_limit.messages_per_second:.0f}秒/条"
            )
            
        except Exception as e:
            self.logger.error(f"显示应用信息失败: {e}")
            
    def signal_handler(self, signum, frame):
        """信号处理器"""
        if self.logger:
            self.logger.info(f"收到信号 {signum}，正在停止应用...")
        self.is_running = False


async def test_config(config_path: str) -> bool:
    """
    测试配置文件
    
    Args:
        config_path: 配置文件路径
        
    Returns:
        配置是否有效
    """
    try:
        config_manager = ConfigManager(config_path)
        config = config_manager.load_config()
        
        print("✅ 配置文件格式正确")
        
        # 测试Telegram连接
        print("🔄 测试Telegram连接...")
        sender = PersonalSender(config.telegram, config.rate_limit)
        
        connected = await sender.connect()
        if connected:
            user_info = sender.get_user_info()
            print(f"✅ Telegram连接成功 - 用户: {user_info['first_name']}")
            await sender.disconnect()
        else:
            print("❌ Telegram连接失败")
            return False
            
        # 验证任务配置
        print(f"📋 检查任务配置...")
        valid_tasks = 0
        for task in config.tasks:
            try:
                if not task.name:
                    print(f"❌ 任务名称不能为空")
                    continue
                    
                if not task.cron and not task.interval:
                    print(f"❌ 任务 {task.name} 必须设置 cron 或 interval")
                    continue
                    
                if not task.target_chats:
                    print(f"❌ 任务 {task.name} 必须设置目标聊天")
                    continue
                    
                # 检查消息文件
                if task.message_file:
                    msg_file = Path(task.message_file)
                    if not msg_file.exists():
                        print(f"⚠️  任务 {task.name} 的消息文件不存在: {task.message_file}")
                    else:
                        print(f"✅ 任务 {task.name} 配置正确")
                        valid_tasks += 1
                        
            except Exception as e:
                print(f"❌ 任务 {task.name} 配置错误: {e}")
                
        print(f"📊 有效任务: {valid_tasks}/{len(config.tasks)}")
        
        if valid_tasks == 0 and len(config.tasks) > 0:
            print("⚠️  没有有效的任务配置")
            
        print("✅ 配置验证完成")
        return True
        
    except Exception as e:
        print(f"❌ 配置验证失败: {e}")
        return False


def main():
    """主函数"""
    parser = argparse.ArgumentParser(
        description='Telegram Personal Sender - 个人账号消息发送器'
    )
    parser.add_argument(
        '--config', '-c',
        default='config/config.yaml',
        help='配置文件路径 (默认: config/config.yaml)'
    )
    parser.add_argument(
        '--test-config', '-t',
        action='store_true',
        help='测试配置文件并退出'
    )
    parser.add_argument(
        '--version', '-v',
        action='version',
        version='Telegram Personal Sender v1.0.0'
    )
    
    args = parser.parse_args()
    
    # 测试配置模式
    if args.test_config:
        print("🔍 测试配置文件...")
        result = asyncio.run(test_config(args.config))
        sys.exit(0 if result else 1)
        
    # 正常运行模式
    app = TelegramPersonalSenderApp(args.config)
    
    # 设置信号处理
    signal.signal(signal.SIGINT, app.signal_handler)
    signal.signal(signal.SIGTERM, app.signal_handler)
    
    try:
        # 初始化并运行
        async def run_app():
            if await app.initialize():
                await app.run()
            else:
                print("应用初始化失败")
                sys.exit(1)
                
        asyncio.run(run_app())
        
    except KeyboardInterrupt:
        print("\n用户中断程序")
    except Exception as e:
        print(f"程序运行失败: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()