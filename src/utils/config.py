"""
配置管理模块
支持多层配置：基础配置 -> 本地配置 -> 环境变量
"""
import os
import yaml
from typing import Dict, Any, Optional, List
from pathlib import Path


class Config:
    """配置管理器"""
    
    def __init__(self, base_dir: Optional[str] = None):
        self.base_dir = Path(base_dir) if base_dir else Path(__file__).parent.parent.parent
        self.config_dir = self.base_dir / "configs"
        self._config: Dict[str, Any] = {}
        self._load_config()
        
    def _load_config(self):
        """加载配置文件"""
        # 1. 首先从环境变量设置默认值
        self._apply_env_defaults()
        
        # 2. 加载基础配置（覆盖环境变量默认值）
        base_config_path = self.config_dir / "config.yaml"
        if base_config_path.exists():
            with open(base_config_path, 'r', encoding='utf-8') as f:
                base_config = yaml.safe_load(f) or {}
                self._deep_merge(self._config, base_config)
                
        # 3. 加载本地配置（最高优先级，覆盖所有其他配置）
        local_config_path = self.config_dir / "config.local.yaml"
        if local_config_path.exists():
            with open(local_config_path, 'r', encoding='utf-8') as f:
                local_config = yaml.safe_load(f) or {}
                self._deep_merge(self._config, local_config)
                
        # 调试日志：输出关键配置
        import logging
        logger = logging.getLogger(__name__)
        logger.info(f"配置加载完成 - Gemini模型: {self.gemini_model}")
        logger.info(f"配置加载完成 - Gemini API Key: {'✅已配置' if self.gemini_api_key else '❌未配置'}")
        logger.info(f"配置加载完成 - OpenAI模型: {self.openai_model}")
        logger.info(f"配置加载完成 - OpenAI API Key: {'✅已配置' if self.openai_api_key else '❌未配置'}")
        logger.info(f"配置加载完成 - OpenAI Base URL: {self.openai_base_url}")
        logger.info(f"配置加载完成 - 跳过已存在分析: {'✅' if self.skip_existing_analysis else '❌'}")
        logger.info(f"飞书文档上传: {'✅' if self.enable_feishu_upload and self.feishu_app_id else '❌'}")
        logger.info(f"配置加载完成 - 批量分析: {'✅' if self.enable_batch_analysis else '❌'}")
        logger.info(f"配置加载完成 - 缓存功能: {'✅' if self.cache_enabled else '❌'}")
        
    def _deep_merge(self, base: Dict[str, Any], update: Dict[str, Any]):
        """深度合并字典"""
        for key, value in update.items():
            if key in base and isinstance(base[key], dict) and isinstance(value, dict):
                self._deep_merge(base[key], value)
            else:
                base[key] = value
                
    def _apply_env_defaults(self):
        """应用环境变量作为默认值（只有配置文件中没有设置时才使用）"""
        # API密钥 - 只有在配置中没有设置时才使用环境变量
        if not self.get('api_keys.gemini_api_key') and (gemini_key := os.getenv('GEMINI_API_KEY')):
            self.set('api_keys.gemini_api_key', gemini_key)
            
        if not self.get('api_keys.openai_api_key') and (openai_key := os.getenv('OPENAI_API_KEY')):
            self.set('api_keys.openai_api_key', openai_key)
            
        if not self.get('api_keys.openai_base_url') and (openai_url := os.getenv('OPENAI_BASE_URL')):
            self.set('api_keys.openai_base_url', openai_url)
            
        # 房间配置 - 只有在配置中没有设置时才使用环境变量
        if not self.get('room.room_id') and (room_id := os.getenv('ROOM_ID')):
            self.set('room.room_id', int(room_id))
            
        if not self.get('room.directory_name') and (room_dir := os.getenv('ROOM_DIRECTORY_NAME')):
            self.set('room.directory_name', room_dir)
            
        # 录播文件配置 - 只有在配置中没有设置时才使用环境变量
        if not self.get('recording.source_dir') and (recordings_dir := os.getenv('RECORDINGS_DIR')):
            self.set('recording.source_dir', recordings_dir)
            
        if not self.get('recording.output_dir') and (output_dir := os.getenv('OUTPUT_DIR')):
            self.set('recording.output_dir', output_dir)
            
        if not self.get('recording.cooldown_time') and (cooldown := os.getenv('RECORDING_COOLDOWN')):
            self.set('recording.cooldown_time', int(cooldown))
            
        # AI模型配置 - 只有在配置中没有设置时才使用环境变量
        if not self.get('analysis.gemini.model') and (gemini_model := os.getenv('GEMINI_MODEL')):
            self.set('analysis.gemini.model', gemini_model)
            
        if not self.get('analysis.openai.model') and (openai_model := os.getenv('OPENAI_MODEL')):
            self.set('analysis.openai.model', openai_model)
            
    def get(self, key: str, default: Any = None) -> Any:
        """获取配置值（支持点号分隔的路径）"""
        keys = key.split('.')
        value = self._config
        
        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default
                
        return value
        
    def set(self, key: str, value: Any):
        """设置配置值（支持点号分隔的路径）"""
        keys = key.split('.')
        config = self._config
        
        for k in keys[:-1]:
            if k not in config:
                config[k] = {}
            config = config[k]
            
        config[keys[-1]] = value
        
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return self._config.copy()
        
    @property
    def room_id(self) -> int:
        """直播间ID"""
        # 优先读取顶级room_id，兼容旧的嵌套格式
        room_id = self.get('room_id') or self.get('room.room_id', 123456)
        return int(room_id)
        
    @property
    def room_directory_name(self) -> str:
        """直播间目录名"""
        # 优先读取顶级room_directory_name，兼容旧的嵌套格式
        directory_name = self.get('room_directory_name') or self.get('room.directory_name', '')
        return directory_name if directory_name else str(self.room_id)
        
    @property
    def recording_source_dir(self) -> str:
        """录播文件源目录"""
        base_dir = self.get('recording.source_dir', '/data/recordings')
        # 使用统一的room_directory_name属性
        directory_name = self.room_directory_name
        return f"{base_dir}/{directory_name}"
        
    @property
    def output_dir(self) -> str:
        """输出目录"""
        return self.get('recording.output_dir', '/data/output')
    
    @property
    def recording_cooldown(self) -> int:
        """录播处理延迟时间（秒）"""
        return self.get('recording.cooldown_time', 300)
        
    @property
    def gemini_api_key(self) -> Optional[str]:
        """Gemini API密钥"""
        return self.get('api_keys.gemini_api_key')
        
    @property
    def openai_api_key(self) -> Optional[str]:
        """OpenAI API密钥"""
        return self.get('api_keys.openai_api_key')
        
    @property
    def gemini_model(self) -> str:
        """Gemini模型名称"""
        return self.get('analysis.gemini.model', 'gemini-2.5-pro-preview-06-05')
        
    @property
    def openai_model(self) -> str:
        """OpenAI模型名称"""
        return self.get('analysis.openai.model', 'gpt-4')
        
    @property
    def openai_base_url(self) -> Optional[str]:
        """OpenAI API基础URL"""
        return self.get('api_keys.openai_base_url')
        
    @property
    def proxy_config(self) -> Dict[str, str]:
        """代理配置"""
        proxy = self.get('proxy', {})
        config = {}
        if http_proxy := proxy.get('http_proxy'):
            config['http'] = http_proxy
            config['https'] = proxy.get('https_proxy', http_proxy)
        return config
    
    @property
    def skip_existing_analysis(self) -> bool:
        """是否跳过已存在的分析结果"""
        return self.get('analysis.skip_existing_analysis', True)
    
    @property
    def enable_batch_analysis(self) -> bool:
        """是否启用批量分析"""
        return self.get('analysis.enable_batch_analysis', False)
    
    @property
    def batch_configs(self) -> List[Dict[str, Any]]:
        """批量分析配置列表"""
        default_configs = [
            {
                "description": "标准",
                "temperature": 0.7,
                "top_p": 0.8,
                "top_k": 40,
                "max_output_tokens": 4096
            }
        ]
        return self.get('analysis.batch_configs', default_configs)
    
    @property
    def cache_enabled(self) -> bool:
        """是否启用缓存"""
        return self.get('analysis.cache.enabled', True)
    
    @property
    def cache_file(self) -> str:
        """缓存文件名"""
        return self.get('analysis.cache.cache_file', 'gemini_files_cache.json')
    
    @property
    def cache_file_path(self) -> str:
        """缓存文件完整路径"""
        return os.path.join(self.output_dir, self.cache_file)
    
    @property
    def upload_timeout(self) -> int:
        """文件上传超时时间（秒）"""
        return self.get('analysis.cache.upload_timeout', 600)
    
    @property
    def upload_max_retries(self) -> int:
        """文件上传最大重试次数"""
        return self.get('analysis.cache.upload_max_retries', 3)
    
    @property
    def upload_retry_delay(self) -> int:
        """文件上传重试间隔（秒）"""
        return self.get('analysis.cache.upload_retry_delay', 15)
    
    # ==================== 飞书配置 ====================
    
    @property
    def feishu_app_id(self) -> str:
        """飞书应用ID"""
        return self.get('api_keys.feishu_app_id', '') or self.get('feishu.app_id', '')
    
    @property
    def feishu_app_secret(self) -> str:
        """飞书应用密钥"""
        return self.get('api_keys.feishu_app_secret', '') or self.get('feishu.app_secret', '')
    
    @property
    def feishu_space_id(self) -> str:
        """飞书知识空间ID"""
        return self.get('api_keys.feishu_space_id', '') or self.get('feishu.space_id', '')
    
    @property
    def feishu_parent_node(self) -> str:
        """飞书父节点ID"""
        return self.get('api_keys.feishu_parent_node', '') or self.get('feishu.parent_node', '')
    
    @property
    def enable_feishu_upload(self) -> bool:
        """是否启用飞书文档上传"""
        # 先检查是否有飞书配置，如果有则默认启用
        has_feishu_config = bool(self.feishu_app_id and self.feishu_app_secret)
        return self._config.get('report.feishu.enabled', has_feishu_config)
    
    @property
    def auto_process_enabled(self) -> bool:
        """是否启用自动处理录播"""
        return self.get('monitor.auto_process_enabled', False)

    def reload_config(self):
        """重新加载配置文件"""
        import logging
        logger = logging.getLogger(__name__)
        logger.info("🔄 重新加载配置文件...")
        
        # 清空当前配置
        self._config.clear()
        
        # 重新加载所有配置
        self._load_config()
        logger.info("✅ 配置文件重新加载完成")

    def get_editable_config(self) -> Dict[str, Any]:
        """获取可编辑的配置项"""
        return {
            'room_id': self.room_id,
            'room_directory_name': self.room_directory_name,
            'recordings_dir': str(self.recording_source_dir),
            'output_dir': str(self.output_dir),
            'recording_cooldown': self.recording_cooldown,
            'enable_feishu_upload': self.enable_feishu_upload,
            'skip_existing_analysis': self.skip_existing_analysis,
            'enable_batch_analysis': self.enable_batch_analysis,
            'cache_enabled': self.cache_enabled,
            'gemini_model': self.gemini_model,
            'openai_model': self.openai_model,
            'monitor': {
                'auto_start': self._config.get('monitor', {}).get('auto_start', True),
                'poll_interval': self._config.get('monitor', {}).get('poll_interval', 15),
                'cooldown_time': self._config.get('monitor', {}).get('cooldown_time', 300),
                'time_buffer_minutes': self._config.get('monitor', {}).get('time_buffer_minutes', 10)
            }
        }

    def update_config(self, updates: Dict[str, Any]) -> bool:
        """更新配置文件"""
        import logging
        logger = logging.getLogger(__name__)
        
        try:
            # 定义需要保存到 config.local.yaml 的配置项
            local_config_keys = {'room_id', 'room_directory_name', 'api_keys', 'proxy', 'feishu'}
            
            # 分离通用配置和本地配置
            general_updates = {}
            local_updates = {}
            
            for key, value in updates.items():
                if key in local_config_keys:
                    local_updates[key] = value
                else:
                    # 特殊处理 recording_cooldown，需要保存到 recording.cooldown_time 路径
                    if key == 'recording_cooldown':
                        if 'recording' not in general_updates:
                            general_updates['recording'] = {}
                        general_updates['recording']['cooldown_time'] = value
                    else:
                        general_updates[key] = value
            
            # 更新 config.yaml (通用配置)
            if general_updates:
                config_path = self.config_dir / "config.yaml"
                if config_path.exists():
                    with open(config_path, 'r', encoding='utf-8') as f:
                        current_config = yaml.safe_load(f) or {}
                else:
                    current_config = {}

                for key, value in general_updates.items():
                    if key == 'monitor' and isinstance(value, dict):
                        if 'monitor' not in current_config:
                            current_config['monitor'] = {}
                        current_config['monitor'].update(value)
                    elif key == 'recording' and isinstance(value, dict):
                        if 'recording' not in current_config:
                            current_config['recording'] = {}
                        current_config['recording'].update(value)
                    else:
                        current_config[key] = value

                with open(config_path, 'w', encoding='utf-8') as f:
                    yaml.dump(current_config, f, default_flow_style=False, allow_unicode=True)
                logger.info(f"✅ 通用配置已更新: {config_path}")
            
            # 更新 config.local.yaml (本地配置)
            if local_updates:
                local_config_path = self.config_dir / "config.local.yaml"
                if local_config_path.exists():
                    with open(local_config_path, 'r', encoding='utf-8') as f:
                        current_local_config = yaml.safe_load(f) or {}
                else:
                    current_local_config = {}

                for key, value in local_updates.items():
                    current_local_config[key] = value

                with open(local_config_path, 'w', encoding='utf-8') as f:
                    yaml.dump(current_local_config, f, default_flow_style=False, allow_unicode=True)
                logger.info(f"✅ 本地配置已更新: {local_config_path}")
            
            # 重新加载配置
            self.reload_config()
            return True
            
        except Exception as e:
            logger.error(f"❌ 更新配置文件失败: {e}")
            return False

    def get_sensitive_config_template(self) -> Dict[str, Any]:
        """获取敏感配置文件模板（用于提示用户配置敏感信息）"""
        return {
            'api_keys': {
                'gemini_api_key': 'your_gemini_api_key_here',
                'openai_api_key': 'your_openai_api_key_here', 
                'openai_base_url': 'your_openai_base_url_here',
                'feishu_app_id': 'your_feishu_app_id_here',
                'feishu_app_secret': 'your_feishu_app_secret_here'
            },
            'feishu': {
                'space_id': 'your_feishu_space_id_here',
                'parent_node': 'your_feishu_parent_node_here'
            },
            'proxy': {
                'http_proxy': 'http://your_proxy:port',
                'https_proxy': 'http://your_proxy:port'
            }
        }

# 全局配置实例
config = Config() 