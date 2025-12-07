"""
微信自动回复
基于 WeChatFerry 实现微信消息监听和关键词自动回复
推荐微信版本:3.9.11.25 或 3.9.12.17
# WeChatFerry - 微信Hook库
# 版本对应关系（必须匹配，否则无法运行）：
#   wcferry 39.3.x  -> 微信 3.9.11.25 或 3.9.12.17
#   wcferry 39.2.x  -> 微信 3.9.10.27
#   wcferry 39.0.x  -> 微信 3.9.2.23
# 微信历史版本下载: https://github.com/tom-snow/wechat-windows-versions

功能：
- 支持精确匹配和包含匹配两种关键词匹配方式
- 支持私聊和群聊自动回复
- 支持黑名单/白名单过滤
- 支持同一联系人冷却时间（防止频繁回复）
- 支持随机延迟回复（模拟人工）
"""

import json # 用于读写JSON文件
import os # 用于操作文件和目录
import random # 用于随机数操作
import sys # 用于操作系统
import time # 用于时间操作
from datetime import datetime # 用于时间操作
from pathlib import Path # 用于操作文件和目录
from typing import Dict, Optional # 用于类型提示

from loguru import logger # 用于日志记录
from wcferry import Wcf, WxMsg # 用于微信操作


class WeChatAutoReply:
    """微信自动回复"""
    
    def __init__(self, config_path: str = "config.json"):
        """
        Args:
            config_path: 配置文件路径
        """
        # 加载配置
        self.config = self._load_config(config_path)
        
        # 初始化日志
        self._setup_logger()
        
        # 记录每个联系人的最后回复时间，用于冷却控制
        self.last_reply_time: Dict[str, float] = {}
        
        # 缓存联系人信息（wxid -> 昵称）
        self.contact_cache: Dict[str, str] = {}
        
        # WeChatFerry 实例，用于微信操作
        self.wcf: Optional[Wcf] = None
        
        # 自己的 wxid
        self.self_wxid: str = ""
    
    def _load_config(self, config_path: str) -> dict:
        """
        加载配置文件
        
        Args:
            config_path: 配置文件路径
            
        Returns:
            配置字典
        """
        try:
            # 打开配置文件并读取内容
            with open(config_path, 'r', encoding='utf-8') as f:
                config = json.load(f) # 加载配置文件，转化成字典
            # 返回配置字典
            return config
        except FileNotFoundError:
            logger.error(f"配置文件 {config_path} 不存在！")
            sys.exit(1)
        except json.JSONDecodeError as e:
            logger.error(f"配置文件格式错误！{e}")
            sys.exit(1)
    
    def _setup_logger(self):
        """配置日志系统"""
        # 移除默认的 handler，避免重复输出日志
        logger.remove()
        
        # 控制台输出，格式化输出日志
        logger.add(
            sys.stdout,
            format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{message}</cyan>",
            level="INFO"
        )
        
        # 文件输出（如果配置启用）
        logging_config = self.config.get("logging", {})
        if logging_config.get("enabled", True):
            log_file = logging_config.get("log_file", "logs/wechat_auto_reply.log")
            log_level = logging_config.get("log_level", "INFO")
            
            # 确保日志目录存在
            log_dir = os.path.dirname(log_file)
            if log_dir:
                Path(log_dir).mkdir(parents=True, exist_ok=True)
            
            logger.add(
                log_file,
                format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {message}",
                level=log_level,
                rotation="10 MB",  # 日志文件达到10MB时自动轮转
                retention="7 days",  # 保留7天的日志
                encoding="utf-8"
            )
    
    def reload_config(self, config_path: str = "config.json"):
        """
        热重载配置文件
        
        Args:
            config_path: 配置文件路径
        """
        try:
            self.config = self._load_config(config_path)
            logger.info("配置文件重新加载成功")
        except Exception as e:
            logger.error(f"配置文件重新加载失败: {e}")
    
    def _is_in_blacklist(self, wxid: str, nickname: str) -> bool:
        """
        检查联系人是否在黑名单中
        
        Args:
            wxid: 微信ID
            nickname: 昵称
            
        Returns:
            是否在黑名单中
        """
        blacklist = self.config.get("blacklist", {})
        if not blacklist.get("enabled", False):
            return False
        
        # 检查 wxid 和 昵称
        if wxid in blacklist.get("wxids", []):
            return True
        if nickname in blacklist.get("nicknames", []):
            return True
        
        return False
    
    def _is_in_whitelist(self, wxid: str, nickname: str) -> bool:
        """
        检查联系人是否在白名单中
        
        Args:
            wxid: 微信ID
            nickname: 昵称
            
        Returns:
            是否在白名单中（白名单未启用时返回True）
        """
        whitelist = self.config.get("whitelist", {})
        if not whitelist.get("enabled", False):
            # 白名单未启用，所有人都可以
            return True
        
        # 检查 wxid 和 昵称
        if wxid in whitelist.get("wxids", []):
            return True
        if nickname in whitelist.get("nicknames", []):
            return True
        
        return False
    
    def _is_in_cooldown(self, wxid: str) -> bool:
        """
        检查联系人是否在冷却时间内
        
        Args:
            wxid: 微信ID
            
        Returns:
            是否在冷却时间内
        """
        settings = self.config.get("settings", {})
        if not settings.get("enable_cooldown", True):
            return False
        
        cooldown_seconds = settings.get("cooldown_seconds", 60)
        last_time = self.last_reply_time.get(wxid, 0)
        
        return (time.time() - last_time) < cooldown_seconds
    
    def _update_cooldown(self, wxid: str):
        """
        更新联系人的最后回复时间
        
        Args:
            wxid: 微信ID
        """
        self.last_reply_time[wxid] = time.time()
    
    def _get_random_delay(self) -> float:
        """
        获取随机延迟时间（秒）
        
        Returns:
            延迟秒数
        """
        settings = self.config.get("settings", {})
        min_delay = settings.get("reply_delay_min", 2.0)
        max_delay = settings.get("reply_delay_max", 5.0)
        return random.uniform(min_delay, max_delay)
    
    def _match_keyword(self, content: str) -> Optional[str]:
        """
        匹配关键词，返回对应的回复内容
        
        Args:
            content: 消息内容
            
        Returns:
            匹配到的回复内容，未匹配返回 None
        """
        rules = self.config.get("rules", [])
        
        for rule in rules:
            # 检查规则是否启用
            if not rule.get("enabled", True):
                continue
            
            keyword = rule.get("keyword", "")
            match_type = rule.get("match_type", "contains")
            reply = rule.get("reply", "")
            
            # 精确匹配
            if match_type == "exact" and content == keyword:
                return reply
            
            # 包含匹配
            if match_type == "contains" and keyword in content:
                return reply
        
        return None
    
    def _get_contact_nickname(self, wxid: str) -> str:
        """
        获取联系人昵称
        
        Args:
            wxid: 微信ID
            
        Returns:
            昵称
        """
        # 先从缓存获取
        if wxid in self.contact_cache:
            return self.contact_cache[wxid]
        
        # 从微信获取
        try:
            contacts = self.wcf.get_contacts()
            for contact in contacts:
                self.contact_cache[contact.get("wxid", "")] = contact.get("name", "")
            
            return self.contact_cache.get(wxid, wxid)
        except Exception:
            return wxid
    
    def _handle_message(self, msg: WxMsg):
        """
        处理接收到的消息
        
        Args:
            msg: 微信消息对象
        """
        try:
            # 只处理文本消息 (type=1)
            if msg.type != 1:
                return
            
            # 忽略自己发的消息
            if msg.sender == self.self_wxid:
                return
            
            # 判断是否是群消息
            is_group = msg.roomid != ""
            
            # 获取发送者信息
            sender_wxid = msg.sender
            sender_nickname = self._get_contact_nickname(sender_wxid)
            
            # 获取聊天对象（私聊是发送者，群聊是群ID）
            chat_id = msg.roomid if is_group else sender_wxid
            
            settings = self.config.get("settings", {})
            
            # 检查是否启用私聊/群聊回复
            if is_group and not settings.get("enable_group_chat", True):
                return
            if not is_group and not settings.get("enable_private_chat", True):
                return
            
            # 群聊是否需要@才回复
            if is_group and settings.get("group_need_at", False):
                # 检查是否@了自己
                if f"@{self.wcf.get_self_info().get('name', '')}" not in msg.content:
                    return
            
            # 黑名单检查
            if self._is_in_blacklist(sender_wxid, sender_nickname):
                logger.debug(f"发送者 {sender_nickname}({sender_wxid}) 在黑名单中，忽略消息")
                return
            
            # 白名单检查
            if not self._is_in_whitelist(sender_wxid, sender_nickname):
                logger.debug(f"发送者 {sender_nickname}({sender_wxid}) 不在白名单中，忽略消息")
                return
            
            # 冷却时间检查
            if self._is_in_cooldown(sender_wxid):
                logger.debug(f"发送者 {sender_nickname}({sender_wxid}) 在冷却时间内，忽略消息")
                return
            
            # 关键词匹配
            content = msg.content.strip()
            reply = self._match_keyword(content)
            
            if reply:
                # 记录日志
                chat_name = self._get_contact_nickname(chat_id) if is_group else sender_nickname
                logger.info(f"收到消息 | {'群聊' if is_group else '私聊'}: {chat_name} | 发送者: {sender_nickname} | 内容: {content}")
                
                # 随机延迟，模拟人工回复
                delay = self._get_random_delay()
                logger.info(f"将在 {delay:.1f} 秒后回复: {reply}")
                time.sleep(delay)
                
                # 发送回复
                self.wcf.send_text(reply, chat_id)
                
                # 更新冷却时间
                self._update_cooldown(sender_wxid)
                
                logger.info(f"已回复 | 目标: {chat_name} | 内容: {reply}")
        
        except Exception as e:
            logger.error(f"处理消息时发生错误: {e}")
    
    def run(self):
        """启动"""
        logger.info("=" * 50)
        logger.info("微信自动回复启动中...")
        logger.info("=" * 50)
        
        try:
            # 初始化 WeChatFerry
            self.wcf = Wcf()
            
            # 获取自己的 wxid
            self_info = self.wcf.get_self_info()
            self.self_wxid = self_info.get("wxid", "")
            self_name = self_info.get("name", "")
            
            logger.info(f"登录账号: {self_name} ({self.self_wxid})")
            
            # 启用消息接收
            self.wcf.enable_receiving_msg()
            logger.info("消息监听已启动，等待新消息...")
            logger.info("-" * 50)
            
            # 打印当前配置的规则
            rules = self.config.get("rules", [])
            logger.info(f"已加载 {len(rules)} 条关键词规则:")
            for rule in rules:
                if rule.get("enabled", True):
                    match_type = "精确匹配" if rule.get("match_type") == "exact" else "包含匹配"
                    logger.info(f"  - [{match_type}] \"{rule.get('keyword')}\" -> \"{rule.get('reply')}\"")
            
            logger.info("-" * 50)
            
            # 消息循环
            while True:
                try:
                    # 获取消息（阻塞方式）
                    msg = self.wcf.get_msg()
                    if msg:
                        self._handle_message(msg)
                except Exception as e:
                    logger.error(f"获取消息时发生错误: {e}")
                    time.sleep(1)
        
        except KeyboardInterrupt:
            logger.info("\n收到停止信号，正在关闭...")
        except Exception as e:
            logger.error(f"程序运行错误: {e}")
        finally:
            # 清理资源
            if self.wcf:
                try:
                    self.wcf.disable_receiving_msg()
                    logger.info("消息监听已关闭")
                except Exception:
                    pass
            
            logger.info("微信自动回复已停止")


def main():
    # 切换到脚本所在目录，确保配置文件可以正确加载
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    
    # 创建并运行自动回复
    auto_reply = WeChatAutoReply("config.json")
    auto_reply.run()


if __name__ == "__main__":
    main()

