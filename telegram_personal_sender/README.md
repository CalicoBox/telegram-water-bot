# Telegram Personal Sender - 个人账号消息发送器

## 项目简介
基于个人Telegram账号的自动消息发送系统，使用Pyrogram库实现。以你的个人身份发送消息，支持定时发送、模板消息、多种文件格式。

## 核心特性
- ✅ 个人账号发送（显示为你的名字）
- ✅ 定时任务调度（Cron表达式支持）
- ✅ 多种消息类型（文本、图片、文档、视频）
- ✅ 模板变量替换
- ✅ 速率控制（5秒一条）
- ✅ 队列管理和重试机制
- ✅ 安全的会话管理

## 项目结构
```
telegram_personal_sender/
├── src/                 # 源代码
├── config/              # 配置文件
├── messages/            # 消息模板
├── logs/               # 日志文件
├── data/               # 数据文件
├── requirements.txt    # 依赖包
├── main.py            # 主程序
└── README.md          # 说明文档
```

## 快速开始

### 1. 获取API凭据
1. 访问 https://my.telegram.org
2. 登录你的Telegram账号
3. 创建应用获取：
   - `api_id` (数字)
   - `api_hash` (字符串)

### 2. 安装依赖
```bash
pip install -r requirements.txt
```

### 3. 配置
复制 `config/config.yaml.template` 为 `config/config.yaml` 并填入你的信息：
```yaml
telegram:
  api_id: 12345
  api_hash: "your_api_hash"
  phone_number: "+86xxxxxxxxxxx"
  session_name: "personal_sender"
```

### 4. 运行
```bash
python main.py
```

## 技术架构

### 核心模块
1. **配置管理** - 安全的配置文件管理
2. **客户端连接** - Pyrogram客户端封装
3. **消息发送** - 多类型消息发送器
4. **任务调度** - APScheduler定时任务
5. **队列管理** - 消息队列和速率控制
6. **模板引擎** - 变量替换和格式化

### 与Bot版本的区别
| 特性 | Bot版本 | 个人账号版本 |
|-----|--------|-------------|
| 发送身份 | 机器人账号 | 你的个人账号 |
| 认证方式 | Bot Token | API ID/Hash + 手机验证 |
| 使用库 | python-telegram-bot | pyrogram |
| 权限限制 | 需要管理员权限 | 个人账号权限 |
| 显示效果 | 来自Bot | 来自你本人 |

## 注意事项
- ⚠️ 请遵守Telegram使用条款
- ⚠️ 避免频繁发送防止账号限制
- ⚠️ 保护好API凭据和会话文件
- ⚠️ 首次运行需要手机验证码验证