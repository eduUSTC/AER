#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
邮箱AI自动回复工具
功能：读取邮件内容，通过Ollama API发送给AI模型生成回复，再自动转发给发件人
支持163邮箱和其他主流邮箱
"""

import imaplib
import email
import smtplib
import time
import json
import os
import logging
import requests
import datetime  # 添加datetime模块导入
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.header import decode_header

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('email_ai_reply.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class EmailAIReply:
    def __init__(self, config_path="config.json"):
        """初始化配置和变量"""
        self.config = self._load_config(config_path)
        self.processed_emails_file = self.config["reply_config"]["processed_emails_file"]
        self.processed_emails = self._load_processed_emails()
        logger.info("邮箱AI自动回复工具已初始化")
    
    def _load_config(self, config_path):
        """加载配置文件"""
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                config = json.load(f)
                # 确保reply_config中包含process_only_one选项，如果没有则添加默认值
                if 'reply_config' not in config:
                    config['reply_config'] = {}
                if 'process_only_one' not in config['reply_config']:
                    config['reply_config']['process_only_one'] = False
                return config
        except Exception as e:
            logger.error(f"加载配置文件失败: {e}")
            raise
    
    def _load_processed_emails(self):
        """加载已处理过的邮件ID列表"""
        try:
            if os.path.exists(self.processed_emails_file):
                with open(self.processed_emails_file, 'r', encoding='utf-8') as f:
                    # 读取所有行并去除空白字符
                    return {line.strip() for line in f if line.strip()}
        except Exception as e:
            logger.error(f"加载已处理邮件列表失败: {e}")
        return set()

    def _save_processed_email(self, email_id):
        """保存已处理的邮件ID"""
        try:
            # 确保email_id不为空
            if email_id:
                self.processed_emails.add(email_id)
                with open(self.processed_emails_file, 'a', encoding='utf-8') as f:
                    f.write(email_id + '\n')
                logger.info(f"已保存处理记录: {email_id}")
        except Exception as e:
            logger.error(f"保存已处理邮件ID失败: {e}")
    
    def _decode_email_header(self, header_value):
        """安全解码邮件头信息"""
        if not header_value:
            return ""
        
        try:
            # 尝试使用email.header.decode_header解码
            decoded_parts = []
            for part, encoding in decode_header(header_value):
                if isinstance(part, bytes):
                    try:
                        if encoding and encoding.lower() != 'unknown-8bit':
                            decoded_parts.append(part.decode(encoding, errors='replace'))
                        else:
                            # 处理未知编码或'unknown-8bit'编码
                            # 尝试几种常见编码
                            for fallback_encoding in ['utf-8', 'latin-1', 'gb2312', 'gbk']:
                                try:
                                    decoded_parts.append(part.decode(fallback_encoding, errors='replace'))
                                    break
                                except:
                                    continue
                            else:
                                # 如果所有编码都失败，使用latin-1编码为文本
                                decoded_parts.append(part.decode('latin-1', errors='replace'))
                    except Exception as inner_e:
                        logger.error(f"解码部分邮件头失败: {inner_e}")
                        decoded_parts.append(part.decode('latin-1', errors='replace'))
                else:
                    decoded_parts.append(str(part))
            return ' '.join(decoded_parts)
        except Exception as e:
            logger.error(f"解码邮件头失败: {e}")
            # 最后尝试直接转换
            if isinstance(header_value, bytes):
                return header_value.decode('latin-1', errors='replace')
            return str(header_value)
    
    def _decode_email_subject(self, encoded_subject):
        """解码邮件主题，使用_email_header方法"""
        return self._decode_email_header(encoded_subject)
    
    def _get_email_content(self, msg):
        """提取邮件正文内容"""
        content = ""
        
        if msg.is_multipart():
            for part in msg.get_payload():
                if part.get_content_type() == 'text/plain':
                    charset = part.get_content_charset() or 'utf-8'
                    # 处理未知编码
                    if charset == 'unknown-8bit':
                        charset = 'latin-1'  # latin-1可以解码任何字节序列
                    try:
                        content += part.get_payload(decode=True).decode(charset, errors='replace')
                    except LookupError:  # 编码不存在
                        logger.warning(f"未知编码: {charset}，尝试使用latin-1")
                        content += part.get_payload(decode=True).decode('latin-1', errors='replace')
                    except Exception as e:
                        logger.error(f"解码邮件内容失败: {e}")
                        content += part.get_payload(decode=True).decode('utf-8', errors='replace')
        else:
            charset = msg.get_content_charset() or 'utf-8'
            # 处理未知编码
            if charset == 'unknown-8bit':
                charset = 'latin-1'  # latin-1可以解码任何字节序列
            try:
                content += msg.get_payload(decode=True).decode(charset, errors='replace')
            except LookupError:  # 编码不存在
                logger.warning(f"未知编码: {charset}，尝试使用latin-1")
                content += msg.get_payload(decode=True).decode('latin-1', errors='replace')
            except Exception as e:
                logger.error(f"解码邮件内容失败: {e}")
                content += msg.get_payload(decode=True).decode('utf-8', errors='replace')
        
        return content.strip()
    
    def generate_ai_reply(self, email_content):
        """通过Ollama API生成AI回复"""
        if not self.config["ai_config"]["use_ai_reply"]:
            return "感谢您的邮件，我会尽快回复您。"
        
        try:
            prompt = f"{self.config['ai_config']['system_prompt']}\n\n用户邮件内容:\n{email_content}\n\n请生成回复:"
            
            payload = {
                "model": self.config["ai_config"]["model"],
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": self.config["ai_config"]["temperature"]
                }
            }
            
            response = requests.post(
                self.config["ai_config"]["api_url"],
                json=payload,
                timeout=60
            )
            
            if response.status_code == 200:
                result = response.json()
                return result.get("response", "").strip()
            else:
                logger.error(f"AI API请求失败: {response.status_code} - {response.text}")
                return "感谢您的邮件，我会尽快回复您。"
        except Exception as e:
            logger.error(f"生成AI回复失败: {e}")
            return "感谢您的邮件，我会尽快回复您。"
    
    def send_reply_email(self, from_email, subject, reply_content, original_message_id):
        """发送回复邮件"""
        try:
            # 创建邮件
            msg = MIMEMultipart()
            msg['From'] = self.config["email_config"]["email"]
            msg['To'] = from_email
            msg['Subject'] = f"{self.config['reply_config']['reply_subject_prefix']}{subject}"
            msg['In-Reply-To'] = original_message_id
            
            # 添加邮件正文
            msg.attach(MIMEText(reply_content, 'plain', 'utf-8'))
            
            # 连接SMTP服务器并发送邮件
            server = smtplib.SMTP_SSL(
                self.config["email_config"]["smtp_server"],
                self.config["email_config"]["smtp_port"]
            )
            server.login(
                self.config["email_config"]["email"],
                self.config["email_config"]["password"]
            )
            server.send_message(msg)
            server.quit()
            
            logger.info(f"已发送回复邮件给: {from_email}")
            return True
        except Exception as e:
            logger.error(f"发送回复邮件失败: {e}")
            return False
    
    def check_and_reply_emails(self):
        """检查新邮件并自动回复"""
        try:
            # 连接IMAP服务器
            mail = imaplib.IMAP4_SSL(
                self.config["email_config"]["imap_server"],
                self.config["email_config"]["imap_port"]
            )
            
            # 登录邮箱
            try:
                mail.login(
                    self.config["email_config"]["email"],
                    self.config["email_config"]["password"]
                )
                logger.info(f"已成功登录邮箱: {self.config['email_config']['email']}")
            except imaplib.IMAP4.error as e:
                error_msg = str(e)
                logger.error(f"邮箱登录失败: {error_msg}")
                if "Unsafe Login" in error_msg or "需要登录网页" in error_msg:
                    logger.error("错误原因: 163邮箱需要设置授权码并开启IMAP/SMTP服务。")
                    logger.error("请按照以下步骤操作:")
                    logger.error("1. 登录163邮箱网页版")
                    logger.error("2. 进入设置->POP3/SMTP/IMAP")
                    logger.error("3. 开启IMAP/SMTP服务")
                    logger.error("4. 生成授权码")
                    logger.error("5. 在config.json中使用授权码替换密码")
                return
            
            # 选择收件箱
            result, data = mail.select("inbox")
            if result != 'OK':
                error_msg = str(data)
                logger.error(f"选择收件箱失败: {error_msg}")
                if "Unsafe Login" in error_msg:
                    logger.error("错误原因: 163邮箱安全限制，需要设置授权码。")
                    logger.error("请参考README.md中的授权码获取步骤。")
                mail.logout()
                return
            
            # 搜索未读邮件
            # 计算10秒前的时间，用于过滤
            time_filter_seconds = self.config["reply_config"].get("time_filter_seconds", 10)
            ten_seconds_ago = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=time_filter_seconds)
            # 格式化时间为IMAP日期格式 (D Mon YYYY HH:MM:SS +0000)
            since_date = ten_seconds_ago.strftime("%d-%b-%Y")
            
            # 搜索最近10秒内收到的未读邮件
            result, data = mail.search(None, "UNSEEN", f"SINCE {since_date}")
            email_ids = data[0].split() if data[0] else []
            
            # 由于SINCE只能精确到天，我们会在后续代码中进一步按秒过滤
            
            logger.info(f"发现 {len(email_ids)} 封未读邮件")
            
            # 如果设置了只处理一封邮件，并且有多封未读邮件，只保留最新的一封
            if self.config["reply_config"].get("process_only_one", False) and len(email_ids) > 1:
                # 按邮件ID排序，通常较大的ID代表较新的邮件
                email_ids = sorted(email_ids, reverse=True)[:1]  # 只保留最新的一封
                logger.info("已设置为只处理最新的一封邮件")
            
            for num in email_ids:
                try:
                    # 获取邮件内容
                    result, data = mail.fetch(num, "(RFC822)")
                    raw_email = data[0][1]
                    
                    # 安全地解析邮件
                    try:
                        msg = email.message_from_bytes(raw_email)
                    except Exception as e:
                        logger.error(f"解析邮件失败: {e}")
                        mail.store(num, '+FLAGS', '\\Seen')  # 标记为已读
                        continue
                    
                    # 获取邮件基本信息（添加编码保护）
                    try:
                        from_email = self._decode_email_header(msg.get("From", ""))
                        subject = self._decode_email_subject(msg.get("Subject", ""))
                        message_id = self._decode_email_header(msg.get("Message-ID", ""))
                    except Exception as e:
                        logger.error(f"获取邮件基本信息失败: {e}")
                        mail.store(num, '+FLAGS', '\\Seen')  # 标记为已读
                        continue
                    
                    # 获取邮件时间
                    date_str = msg.get("Date", "")
                    email_time = None
                    
                    if date_str:
                        try:
                            # 解析邮件时间
                            email_time = email.utils.parsedate_to_datetime(date_str)
                            # 确保email_time是UTC时间
                            if email_time.tzinfo is None:
                                # 如果没有时区信息，假设是UTC时间
                                email_time = email_time.replace(tzinfo=datetime.timezone.utc)
                            else:
                                # 如果有时区信息，转换为UTC
                                email_time = email_time.astimezone(datetime.timezone.utc)
                        except Exception as e:
                            logger.info(f"解析邮件时间失败: {e}，跳过此邮件")
                            mail.store(num, '+FLAGS', '\\Seen')  # 标记为已读
                            continue
                    
                    # 检查邮件时间是否在指定的时间范围内（默认10秒）
                    time_filter_seconds = self.config["reply_config"].get("time_filter_seconds", 30)
                    current_time = datetime.datetime.now(datetime.timezone.utc)
                    
                    if email_time:
                        time_diff = current_time - email_time
                        if time_diff.total_seconds() > time_filter_seconds:
                            logger.info(f"跳过超过{time_filter_seconds}秒的邮件: 主题={subject}, 时间差={time_diff.total_seconds():.1f}秒")
                            mail.store(num, '+FLAGS', '\\Seen')  # 标记为已读
                            continue
                    else:
                        logger.warning(f"无法获取邮件时间，跳过: 主题={subject}")
                        mail.store(num, '+FLAGS', '\\Seen')  # 标记为已读
                        continue
                    
                    # 过滤系统邮件和特定邮箱地址
                    # 从配置文件中获取要过滤的邮箱列表，如果没有则使用默认值
                    filtered_emails = self.config["reply_config"].get("filtered_emails", ["apple.com", "xiyu@ninan.ink"])
                    skip_email = False
                    
                    for email_pattern in filtered_emails:
                        if email_pattern.lower() in from_email.lower():
                            skip_email = True
                            logger.info(f"跳过系统/指定邮箱邮件: {from_email}")
                            mail.store(num, '+FLAGS', '\\Seen')  # 标记为已读
                            break
                    
                    if skip_email:
                        continue
                    
                    # 使用Message-ID作为唯一标识符，更稳定可靠
                    if not message_id:
                        try:
                            message_id = f"fallback-{num.decode('utf-8', errors='replace')}"
                            logger.warning(f"邮件没有Message-ID，使用备用ID: {message_id}")
                        except Exception as e:
                            logger.error(f"生成备用ID失败: {e}")
                            mail.store(num, '+FLAGS', '\\Seen')  # 标记为已读
                            continue
                    
                    # 检查是否已经处理过这封邮件
                    if message_id in self.processed_emails:
                        logger.info(f"邮件已处理过，跳过: 主题={subject}")
                        mail.store(num, '+FLAGS', '\\Seen')  # 标记为已读
                        continue
                    
                    logger.info(f"处理邮件: 发件人={from_email}, 主题={subject}")
                    
                    # 提取邮件正文（已增强编码处理）
                    try:
                        email_content = self._get_email_content(msg)
                        logger.info(f"邮件内容长度: {len(email_content)} 字符")
                    except Exception as e:
                        logger.error(f"提取邮件内容失败: {e}")
                        mail.store(num, '+FLAGS', '\\Seen')  # 标记为已读
                        continue
                    
                    # 生成AI回复
                    try:
                        reply_content = self.generate_ai_reply(email_content)
                        logger.info(f"生成回复长度: {len(reply_content)} 字符")
                    except Exception as e:
                        logger.error(f"生成AI回复失败: {e}")
                        mail.store(num, '+FLAGS', '\\Seen')  # 标记为已读
                        continue
                    
                    # 发送回复
                    try:
                        self.send_reply_email(from_email, subject, reply_content, message_id)
                    except Exception as e:
                        logger.error(f"发送回复失败: {e}")
                        mail.store(num, '+FLAGS', '\\Seen')  # 标记为已读
                        continue
                    
                    # 标记为已处理（使用Message-ID而不是IMAP序号）
                    try:
                        self._save_processed_email(message_id)
                    except Exception as e:
                        logger.error(f"保存已处理ID失败: {e}")
                    
                    # 标记邮件为已读
                    mail.store(num, '+FLAGS', '\\Seen')
                    
                    # 如果只需要处理一封邮件，处理完后退出循环
                    if self.config["reply_config"].get("process_only_one", False):
                        logger.info("已处理完最新的一封邮件，停止处理")
                        break
                    
                    # 避免频繁操作
                    time.sleep(2)
                except Exception as e:
                    # 捕获单封邮件处理中的所有异常
                    logger.error(f"处理邮件时发生错误: {e}")
                    # 标记为已读，避免重复处理
                    try:
                        mail.store(num, '+FLAGS', '\\Seen')
                    except:
                        pass
            
            # 关闭连接
            mail.close()
            mail.logout()
            
        except Exception as e:
            logger.error(f"检查邮件失败: {e}")
    
    def run(self):
        """运行主程序"""
        logger.info("邮箱AI自动回复工具已启动")
        logger.info(f"检查间隔: {self.config['reply_config']['check_interval']} 秒")
        
        while True:
            try:
                self.check_and_reply_emails()
                logger.info(f"等待 {self.config['reply_config']['check_interval']} 秒后再次检查")
                time.sleep(self.config["reply_config"]["check_interval"])
            except KeyboardInterrupt:
                logger.info("用户中断，程序退出")
                break
            except Exception as e:
                logger.error(f"运行出错: {e}")
                time.sleep(60)  # 出错后等待60秒再重试

if __name__ == "__main__":
    try:
        app = EmailAIReply()
        app.run()
    except Exception as e:
        logger.error(f"程序启动失败: {e}")
        input("按回车键退出...")