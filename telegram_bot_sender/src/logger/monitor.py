"""
系统监控器 - 负责系统运行状态监控和性能统计
"""
import asyncio
import threading
import time
import psutil
from typing import Dict, List, Any, Optional, Callable
from datetime import datetime, timedelta
from dataclasses import dataclass, asdict
import logging
import json


@dataclass
class SystemMetrics:
    """系统指标"""
    timestamp: str
    cpu_percent: float
    memory_percent: float
    memory_used_mb: float
    memory_total_mb: float
    disk_percent: float
    disk_used_gb: float
    disk_total_gb: float
    network_sent_mb: float
    network_recv_mb: float
    active_threads: int
    active_tasks: int


@dataclass
class ApplicationMetrics:
    """应用指标"""
    timestamp: str
    uptime_seconds: int
    total_messages_sent: int
    total_messages_failed: int
    messages_per_minute: float
    active_tasks: int
    pending_messages: int
    error_rate: float
    avg_response_time_ms: float


@dataclass
class Alert:
    """告警信息"""
    id: str
    timestamp: str
    level: str  # INFO, WARNING, ERROR, CRITICAL
    category: str
    title: str
    description: str
    metrics: Dict[str, Any]
    resolved: bool = False
    resolved_at: Optional[str] = None


class SystemMonitor:
    """
    系统监控器
    
    功能:
    - 系统资源监控
    - 应用性能监控
    - 告警管理
    - 历史数据记录
    """
    
    def __init__(self, collect_interval: int = 60):
        """
        初始化系统监控器
        
        Args:
            collect_interval: 数据收集间隔（秒）
        """
        self.collect_interval = collect_interval
        self._running = False
        self._monitor_task: Optional[asyncio.Task] = None
        
        # 数据存储
        self._system_metrics: List[SystemMetrics] = []
        self._app_metrics: List[ApplicationMetrics] = []
        self._alerts: List[Alert] = []
        
        # 应用统计
        self._app_start_time = datetime.now()
        self._message_stats = {
            'total_sent': 0,
            'total_failed': 0,
            'recent_sent': [],  # 最近1小时的发送记录
            'recent_response_times': []  # 最近响应时间
        }
        
        # 告警规则
        self._alert_rules = {
            'cpu_high': {'threshold': 80, 'duration': 300},     # CPU使用率高于80%持续5分钟
            'memory_high': {'threshold': 90, 'duration': 300},   # 内存使用率高于90%持续5分钟
            'disk_high': {'threshold': 95, 'duration': 600},     # 磁盘使用率高于95%持续10分钟
            'error_rate_high': {'threshold': 0.1, 'duration': 300}, # 错误率高于10%持续5分钟
            'queue_full': {'threshold': 900, 'duration': 60}     # 消息队列超过900条持续1分钟
        }
        
        # 告警状态跟踪
        self._alert_states: Dict[str, Dict] = {}
        
        # 回调函数
        self._alert_callbacks: List[Callable] = []
        
        self.logger = logging.getLogger(__name__)
        
    async def start(self) -> None:
        """启动监控"""
        if self._running:
            return
            
        self._running = True
        self._monitor_task = asyncio.create_task(self._monitor_loop())
        self.logger.info(f"系统监控器已启动，数据收集间隔: {self.collect_interval}秒")
        
    async def stop(self) -> None:
        """停止监控"""
        self._running = False
        
        if self._monitor_task:
            try:
                await asyncio.wait_for(self._monitor_task, timeout=5.0)
            except asyncio.TimeoutError:
                self._monitor_task.cancel()
                
        self.logger.info("系统监控器已停止")
        
    async def _monitor_loop(self) -> None:
        """监控主循环"""
        while self._running:
            try:
                # 收集系统指标
                system_metrics = await self._collect_system_metrics()
                self._system_metrics.append(system_metrics)
                
                # 收集应用指标
                app_metrics = await self._collect_app_metrics()
                self._app_metrics.append(app_metrics)
                
                # 检查告警条件
                await self._check_alerts(system_metrics, app_metrics)
                
                # 清理旧数据（保留最近24小时）
                self._cleanup_old_data()
                
                # 等待下次收集
                await asyncio.sleep(self.collect_interval)
                
            except Exception as e:
                self.logger.error(f"监控数据收集异常: {e}")
                await asyncio.sleep(min(self.collect_interval, 60))
                
    async def _collect_system_metrics(self) -> SystemMetrics:
        """收集系统指标"""
        # CPU使用率
        cpu_percent = psutil.cpu_percent(interval=1)
        
        # 内存信息
        memory = psutil.virtual_memory()
        memory_percent = memory.percent
        memory_used_mb = memory.used / (1024 * 1024)
        memory_total_mb = memory.total / (1024 * 1024)
        
        # 磁盘信息
        disk = psutil.disk_usage('/')
        disk_percent = (disk.used / disk.total) * 100
        disk_used_gb = disk.used / (1024 * 1024 * 1024)
        disk_total_gb = disk.total / (1024 * 1024 * 1024)
        
        # 网络信息
        network = psutil.net_io_counters()
        network_sent_mb = network.bytes_sent / (1024 * 1024)
        network_recv_mb = network.bytes_recv / (1024 * 1024)
        
        # 线程和任务数
        active_threads = threading.active_count()
        
        # 获取当前事件循环中的任务数
        try:
            loop = asyncio.get_running_loop()
            active_tasks = len([task for task in asyncio.all_tasks(loop) if not task.done()])
        except RuntimeError:
            active_tasks = 0
            
        return SystemMetrics(
            timestamp=datetime.now().isoformat(),
            cpu_percent=cpu_percent,
            memory_percent=memory_percent,
            memory_used_mb=memory_used_mb,
            memory_total_mb=memory_total_mb,
            disk_percent=disk_percent,
            disk_used_gb=disk_used_gb,
            disk_total_gb=disk_total_gb,
            network_sent_mb=network_sent_mb,
            network_recv_mb=network_recv_mb,
            active_threads=active_threads,
            active_tasks=active_tasks
        )
        
    async def _collect_app_metrics(self) -> ApplicationMetrics:
        """收集应用指标"""
        now = datetime.now()
        uptime_seconds = int((now - self._app_start_time).total_seconds())
        
        # 计算最近一分钟的消息发送速率
        one_minute_ago = now - timedelta(minutes=1)
        recent_messages = [
            timestamp for timestamp in self._message_stats['recent_sent']
            if timestamp > one_minute_ago
        ]
        messages_per_minute = len(recent_messages)
        
        # 计算错误率
        total_messages = self._message_stats['total_sent'] + self._message_stats['total_failed']
        error_rate = (self._message_stats['total_failed'] / total_messages) if total_messages > 0 else 0
        
        # 计算平均响应时间
        recent_response_times = self._message_stats['recent_response_times'][-100:]  # 最近100次
        avg_response_time_ms = sum(recent_response_times) / len(recent_response_times) if recent_response_times else 0
        
        return ApplicationMetrics(
            timestamp=now.isoformat(),
            uptime_seconds=uptime_seconds,
            total_messages_sent=self._message_stats['total_sent'],
            total_messages_failed=self._message_stats['total_failed'],
            messages_per_minute=messages_per_minute,
            active_tasks=0,  # 这个值需要从外部组件获取
            pending_messages=0,  # 这个值需要从消息队列获取
            error_rate=error_rate,
            avg_response_time_ms=avg_response_time_ms
        )
        
    async def _check_alerts(self, system_metrics: SystemMetrics, app_metrics: ApplicationMetrics) -> None:
        """检查告警条件"""
        current_time = datetime.now()
        
        # CPU使用率告警
        await self._check_threshold_alert(
            'cpu_high',
            system_metrics.cpu_percent,
            self._alert_rules['cpu_high'],
            f"CPU使用率过高: {system_metrics.cpu_percent:.1f}%",
            current_time
        )
        
        # 内存使用率告警
        await self._check_threshold_alert(
            'memory_high',
            system_metrics.memory_percent,
            self._alert_rules['memory_high'],
            f"内存使用率过高: {system_metrics.memory_percent:.1f}%",
            current_time
        )
        
        # 磁盘使用率告警
        await self._check_threshold_alert(
            'disk_high',
            system_metrics.disk_percent,
            self._alert_rules['disk_high'],
            f"磁盘使用率过高: {system_metrics.disk_percent:.1f}%",
            current_time
        )
        
        # 错误率告警
        await self._check_threshold_alert(
            'error_rate_high',
            app_metrics.error_rate,
            self._alert_rules['error_rate_high'],
            f"消息发送错误率过高: {app_metrics.error_rate:.1%}",
            current_time
        )
        
    async def _check_threshold_alert(self, 
                                   alert_key: str,
                                   current_value: float,
                                   rule: Dict[str, Any],
                                   alert_message: str,
                                   current_time: datetime) -> None:
        """检查阈值告警"""
        threshold = rule['threshold']
        duration = rule['duration']
        
        if alert_key not in self._alert_states:
            self._alert_states[alert_key] = {
                'triggered': False,
                'first_trigger_time': None,
                'alert_id': None
            }
            
        state = self._alert_states[alert_key]
        
        if current_value > threshold:
            if not state['triggered']:
                # 首次触发
                state['triggered'] = True
                state['first_trigger_time'] = current_time
            elif current_time - state['first_trigger_time'] >= timedelta(seconds=duration):
                # 持续时间达到阈值，生成告警
                if not state['alert_id']:
                    alert = await self._create_alert(
                        'WARNING',
                        'performance',
                        alert_message,
                        f"指标值 {current_value:.2f} 超过阈值 {threshold} 持续 {duration} 秒",
                        {'value': current_value, 'threshold': threshold, 'duration': duration}
                    )
                    state['alert_id'] = alert.id
        else:
            if state['triggered']:
                # 恢复正常
                if state['alert_id']:
                    await self._resolve_alert(state['alert_id'])
                    
                # 重置状态
                state['triggered'] = False
                state['first_trigger_time'] = None
                state['alert_id'] = None
                
    async def _create_alert(self,
                           level: str,
                           category: str,
                           title: str,
                           description: str,
                           metrics: Dict[str, Any]) -> Alert:
        """创建告警"""
        alert = Alert(
            id=f"alert_{int(time.time())}_{len(self._alerts)}",
            timestamp=datetime.now().isoformat(),
            level=level,
            category=category,
            title=title,
            description=description,
            metrics=metrics
        )
        
        self._alerts.append(alert)
        
        # 调用回调函数
        for callback in self._alert_callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    await callback(alert)
                else:
                    callback(alert)
            except Exception as e:
                self.logger.error(f"告警回调函数执行异常: {e}")
                
        self.logger.warning(f"生成告警: {title}")
        return alert
        
    async def _resolve_alert(self, alert_id: str) -> bool:
        """解决告警"""
        for alert in self._alerts:
            if alert.id == alert_id and not alert.resolved:
                alert.resolved = True
                alert.resolved_at = datetime.now().isoformat()
                
                self.logger.info(f"告警已解决: {alert.title}")
                return True
                
        return False
        
    def _cleanup_old_data(self) -> None:
        """清理旧数据"""
        cutoff_time = datetime.now() - timedelta(hours=24)
        cutoff_str = cutoff_time.isoformat()
        
        # 清理系统指标
        self._system_metrics = [
            m for m in self._system_metrics
            if m.timestamp > cutoff_str
        ]
        
        # 清理应用指标
        self._app_metrics = [
            m for m in self._app_metrics
            if m.timestamp > cutoff_str
        ]
        
        # 清理消息统计中的旧数据
        one_hour_ago = datetime.now() - timedelta(hours=1)
        self._message_stats['recent_sent'] = [
            timestamp for timestamp in self._message_stats['recent_sent']
            if timestamp > one_hour_ago
        ]
        
        # 限制响应时间记录数量
        if len(self._message_stats['recent_response_times']) > 1000:
            self._message_stats['recent_response_times'] = self._message_stats['recent_response_times'][-500:]
            
    def record_message_sent(self, response_time_ms: float = 0) -> None:
        """记录消息发送成功"""
        self._message_stats['total_sent'] += 1
        self._message_stats['recent_sent'].append(datetime.now())
        
        if response_time_ms > 0:
            self._message_stats['recent_response_times'].append(response_time_ms)
            
    def record_message_failed(self) -> None:
        """记录消息发送失败"""
        self._message_stats['total_failed'] += 1
        
    def add_alert_callback(self, callback: Callable) -> None:
        """添加告警回调函数"""
        self._alert_callbacks.append(callback)
        
    def remove_alert_callback(self, callback: Callable) -> bool:
        """移除告警回调函数"""
        if callback in self._alert_callbacks:
            self._alert_callbacks.remove(callback)
            return True
        return False
        
    def get_current_status(self) -> Dict[str, Any]:
        """获取当前系统状态"""
        if not self._system_metrics or not self._app_metrics:
            return {'status': 'no_data'}
            
        latest_system = self._system_metrics[-1]
        latest_app = self._app_metrics[-1]
        
        # 活跃告警数量
        active_alerts = len([a for a in self._alerts if not a.resolved])
        
        return {
            'status': 'running' if self._running else 'stopped',
            'uptime_seconds': latest_app.uptime_seconds,
            'system': asdict(latest_system),
            'application': asdict(latest_app),
            'alerts': {
                'total': len(self._alerts),
                'active': active_alerts,
                'resolved': len(self._alerts) - active_alerts
            }
        }
        
    def get_metrics_history(self, hours: int = 24) -> Dict[str, Any]:
        """获取指标历史数据"""
        cutoff_time = datetime.now() - timedelta(hours=hours)
        cutoff_str = cutoff_time.isoformat()
        
        system_history = [
            asdict(m) for m in self._system_metrics
            if m.timestamp > cutoff_str
        ]
        
        app_history = [
            asdict(m) for m in self._app_metrics
            if m.timestamp > cutoff_str
        ]
        
        return {
            'time_range_hours': hours,
            'system_metrics': system_history,
            'app_metrics': app_history
        }
        
    def get_alerts(self, 
                  resolved: Optional[bool] = None,
                  level: Optional[str] = None,
                  category: Optional[str] = None,
                  limit: int = 50) -> List[Dict[str, Any]]:
        """获取告警列表"""
        filtered_alerts = self._alerts
        
        # 过滤条件
        if resolved is not None:
            filtered_alerts = [a for a in filtered_alerts if a.resolved == resolved]
            
        if level:
            filtered_alerts = [a for a in filtered_alerts if a.level == level]
            
        if category:
            filtered_alerts = [a for a in filtered_alerts if a.category == category]
            
        # 按时间倒序排列
        filtered_alerts.sort(key=lambda x: x.timestamp, reverse=True)
        
        return [asdict(alert) for alert in filtered_alerts[:limit]]
        
    def set_alert_rule(self, rule_name: str, threshold: float, duration: int) -> None:
        """设置告警规则"""
        self._alert_rules[rule_name] = {
            'threshold': threshold,
            'duration': duration
        }
        
        self.logger.info(f"已更新告警规则: {rule_name}, 阈值: {threshold}, 持续时间: {duration}秒")
        
    def reset_statistics(self) -> None:
        """重置统计数据"""
        self._message_stats = {
            'total_sent': 0,
            'total_failed': 0,
            'recent_sent': [],
            'recent_response_times': []
        }
        
        self.logger.info("已重置监控统计数据")