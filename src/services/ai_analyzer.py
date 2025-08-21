"""
AI分析服务 - 调用Gemini和OpenAI进行内容分析
支持批量分析、缓存机制、跳过已存在分析等功能
"""
import logging
import time
import os
import json
import asyncio
from pathlib import Path
from typing import Dict, Any, Optional, List
from ..utils.config import config
from .cache_manager import CacheManager

logger = logging.getLogger(__name__)

class AIAnalyzer:
    """AI分析器 - 负责调用各种AI服务进行内容分析"""
    
    def __init__(self):
        # AI服务配置
        self.gemini_api_key = config.gemini_api_key
        self.gemini_model = config.gemini_model
        
        self.openai_api_key = config.openai_api_key
        self.openai_model = config.openai_model
        self.openai_base_url = config.openai_base_url
        
        # 代理配置
        self.proxy_config = config.proxy_config
        
        # 批量分析配置
        self.skip_existing_analysis = config.skip_existing_analysis
        self.enable_batch_analysis = config.enable_batch_analysis
        self.batch_configs = config.batch_configs
        
        # 重试配置
        self.max_retries = 3
        self.retry_delay = 5
        self.request_timeout = 300  # 5分钟超时
        
        # 缓存管理器
        self.cache_manager = None
        if config.cache_enabled:
            self.cache_manager = CacheManager(config.cache_file_path)
        
        logger.info("AI分析器初始化完成")
        logger.info(f"Gemini模型: {self.gemini_model} {'✅' if self.gemini_api_key else '❌未配置密钥'}")
        logger.info(f"OpenAI模型: {self.openai_model} {'✅' if self.openai_api_key else '❌未配置密钥'}")
        logger.info(f"OpenAI Base URL: {self.openai_base_url}")
        logger.info(f"代理配置: {self.proxy_config}")
        logger.info(f"超时配置: {self.request_timeout}秒，最大重试: {self.max_retries}次")
        logger.info(f"跳过已存在分析: {'✅' if self.skip_existing_analysis else '❌'}")
        logger.info(f"批量分析: {'✅' if self.enable_batch_analysis else '❌'}")
        logger.info(f"缓存功能: {'✅' if self.cache_manager else '❌'}")
        
        if self.cache_manager:
            cache_stats = self.cache_manager.get_cache_stats()
            logger.info(f"缓存统计: {cache_stats['total_entries']}个条目, {cache_stats['total_size_mb']}MB")
    
    async def analyze_audio_and_danmaku(
        self,
        audio_file: str,
        danmaku_file: str,
        system_prompt: Optional[str] = None,
        progress_callback: Optional[callable] = None,
        log_callback: Optional[callable] = None
    ) -> Dict[str, Any]:
        """
        分析音频和弹幕内容（支持批量分析）
        
        Args:
            audio_file: 音频文件路径
            danmaku_file: 弹幕文件路径
            system_prompt: 系统提示词
            progress_callback: 进度回调
            log_callback: 日志回调
            
        Returns:
            分析结果
        """
        try:
            await self._log(log_callback, "🤖 开始AI多模态分析")
            await self._progress(progress_callback, 10, "准备分析环境")
            
            # 读取弹幕内容
            danmaku_content = await self._read_file_async(danmaku_file)
            await self._progress(progress_callback, 30, "读取弹幕内容")
            await self._log(log_callback, f"读取弹幕文件: {len(danmaku_content)} 字符")
            
            # 准备提示词
            if not system_prompt:
                system_prompt = self._get_default_system_prompt()
            
            prompt = f"{system_prompt}\n\n弹幕内容:\n{danmaku_content}"
            
            # 选择可用的AI服务
            if self.gemini_api_key:
                await self._log(log_callback, f"使用Gemini {self.gemini_model}进行分析")
                
                if self.enable_batch_analysis and len(self.batch_configs) > 1:
                    await self._log(log_callback, f"批量分析模式: {len(self.batch_configs)}种配置")
                    result = await self._batch_analyze_with_gemini(audio_file, prompt, progress_callback, log_callback)
                else:
                    await self._log(log_callback, "单次分析模式")
                    result = await self._analyze_with_gemini(audio_file, prompt)
                    
            elif self.openai_api_key:
                await self._log(log_callback, f"使用OpenAI {self.openai_model}进行分析")
                result = await self._analyze_with_openai(audio_file, prompt)
            else:
                raise ValueError("未配置任何AI服务的API密钥")
            
            await self._progress(progress_callback, 90, "AI分析完成")
            await self._log(log_callback, "✅ AI分析完成")
            
            return {
                'success': True,
                'analysis_result': result,
                'audio_file': audio_file,
                'danmaku_file': danmaku_file,
                'model_used': self.gemini_model if self.gemini_api_key else self.openai_model,
                'is_batch_analysis': self.enable_batch_analysis and len(self.batch_configs) > 1
            }
            
        except Exception as e:
            error_msg = f"AI分析失败: {str(e)}"
            await self._log(log_callback, f"❌ {error_msg}")
            raise e
    
    async def _batch_analyze_with_gemini(
        self, 
        audio_file: str, 
        prompt: str, 
        progress_callback: Optional[callable] = None,
        log_callback: Optional[callable] = None
    ) -> Dict[str, Any]:
        """使用Gemini进行批量分析"""
        import google.generativeai as genai
        from pathlib import Path
        
        output_dir = Path(config.output_dir)
        audio_path = Path(audio_file)
        
        # 配置API和代理
        genai.configure(api_key=self.gemini_api_key)
        await self._setup_proxy()
        
        try:
            # 上传音频文件（只上传一次，所有分析共用）
            await self._log(log_callback, "📤 准备上传音频文件...")
            
            if self.cache_manager:
                file_uri = await asyncio.to_thread(
                    self.cache_manager.upload_file_with_cache,
                    str(audio_path),
                    config.upload_max_retries,
                    config.upload_retry_delay,
                    config.upload_timeout
                )
            else:
                await self._log(log_callback, "⚠️ 缓存未启用，直接上传")
                uploaded_file = await asyncio.to_thread(genai.upload_file, path=str(audio_path))
                file_uri = uploaded_file.uri
            
            await self._log(log_callback, f"✅ 音频文件上传完成: {file_uri}")
            
            # 执行批量分析
            analysis_results = []
            total_configs = len(self.batch_configs)
            
            for idx, config_item in enumerate(self.batch_configs, 1):
                description = config_item.get('description', f'配置{idx}')
                
                # 生成输出文件名
                output_name = f"analysis_{audio_path.stem}_{idx}_{description}"
                output_file = output_dir / f"{output_name}.json"
                
                # 检查是否跳过已存在的分析
                if self.skip_existing_analysis and output_file.exists():
                    await self._log(log_callback, f"⏭️ 跳过已存在的分析 {idx}/{total_configs} ({description}): {output_file}")
                    
                    # 读取已存在的结果
                    try:
                        with open(output_file, 'r', encoding='utf-8') as f:
                            existing_result = json.load(f)
                        analysis_results.append({
                            'config': config_item,
                            'result': existing_result,
                            'output_file': str(output_file),
                            'skipped': True
                        })
                    except Exception as e:
                        await self._log(log_callback, f"⚠️ 读取已存在分析失败: {e}")
                    
                    continue
                
                await self._log(log_callback, f"🔄 开始分析 {idx}/{total_configs} ({description})")
                await self._progress(progress_callback, 40 + (idx-1) * 40 // total_configs, f"分析 {idx}/{total_configs}")
                
                # 执行单次分析
                try:
                    gen_config = {k: v for k, v in config_item.items() if k != 'description'}
                    
                    result = await self._single_gemini_analysis_with_logs(file_uri, prompt, gen_config, log_callback, idx, total_configs, description)
                    
                    # 保存结果
                    result_data = {
                        'timestamp': time.time(),
                        'analysis': result.get('analysis', ''),
                        'status': 'success',
                        'config': config_item,
                        'file_uri': file_uri,
                        'audio_file': str(audio_path)
                    }
                    
                    with open(output_file, 'w', encoding='utf-8') as f:
                        json.dump(result_data, f, indent=2, ensure_ascii=False)
                    
                    analysis_results.append({
                        'config': config_item,
                        'result': result_data,
                        'output_file': str(output_file),
                        'skipped': False
                    })
                    
                    await self._log(log_callback, f"✅ 完成分析 {idx}/{total_configs} ({description})")
                    
                except Exception as e:
                    await self._log(log_callback, f"❌ 分析失败 {idx}/{total_configs} ({description}): 所有重试均失败 - {e}")
                    
                    # 记录失败结果
                    error_data = {
                        'timestamp': time.time(),
                        'analysis': '',
                        'status': 'failed',
                        'error': str(e),
                        'config': config_item
                    }
                    
                    analysis_results.append({
                        'config': config_item,
                        'result': error_data,
                        'output_file': str(output_file),
                        'skipped': False,
                        'failed': True
                    })
            
            # 汇总结果
            successful_count = sum(1 for r in analysis_results if not r.get('failed', False))
            skipped_count = sum(1 for r in analysis_results if r.get('skipped', False))
            failed_count = sum(1 for r in analysis_results if r.get('failed', False))
            
            await self._log(log_callback, f"📊 批量分析完成: 成功{successful_count}个, 跳过{skipped_count}个, 失败{failed_count}个")
            
            return {
                'model': self.gemini_model,
                'api_configured': True,
                'batch_results': analysis_results,
                'summary': {
                    'total': len(analysis_results),
                    'successful': successful_count,
                    'skipped': skipped_count,
                    'failed': failed_count
                },
                'file_uri': file_uri,
                'audio_file': str(audio_path)
            }
            
        finally:
            await self._restore_proxy()
    
    async def _single_gemini_analysis(self, file_uri: str, prompt: str, generation_config: Dict[str, Any]) -> Dict[str, Any]:
        """执行单次Gemini分析（无详细日志版本）"""
        import google.generativeai as genai
        
        for attempt in range(1, self.max_retries + 1):
            try:
                logger.debug(f"Gemini分析尝试 {attempt}/{self.max_retries}")
                
                model = genai.GenerativeModel(self.gemini_model)
                
                # 构建内容
                contents = [
                    {"role": "user", "parts": [{"text": prompt}]},
                    {"role": "user", "parts": [{"file_data": {"mime_type": "audio/mp3", "file_uri": file_uri}}]}
                ]
                
                response = await asyncio.wait_for(
                    asyncio.to_thread(
                        model.generate_content,
                        contents=contents,
                        generation_config=generation_config
                    ),
                    timeout=self.request_timeout
                )
                
                # 使用安全的文本提取方法
                analysis_text = self._extract_text_safely(response)
                
                logger.debug(f"Gemini分析成功 (尝试 {attempt})")
                return {
                    'analysis': analysis_text,
                    'attempt': attempt,
                    'token_usage': {
                        'prompt_tokens': response.usage_metadata.prompt_token_count if hasattr(response, 'usage_metadata') else 0,
                        'completion_tokens': response.usage_metadata.candidates_token_count if hasattr(response, 'usage_metadata') else 0,
                        'total_tokens': response.usage_metadata.total_token_count if hasattr(response, 'usage_metadata') else 0
                    }
                }
                
            except asyncio.TimeoutError:
                logger.warning(f"Gemini分析超时 (尝试 {attempt}/{self.max_retries})")
                if attempt < self.max_retries:
                    await asyncio.sleep(self.retry_delay * attempt)
                else:
                    raise Exception("分析请求超时")
                    
            except Exception as e:
                error_msg = str(e)
                logger.warning(f"Gemini分析失败 (尝试 {attempt}/{self.max_retries}): {error_msg}")
                
                if attempt < self.max_retries:
                    await asyncio.sleep(self.retry_delay * attempt)
                else:
                    raise Exception(f"分析失败: {error_msg}")
    
    async def _single_gemini_analysis_with_logs(
        self, 
        file_uri: str, 
        prompt: str, 
        generation_config: Dict[str, Any],
        log_callback: Optional[callable],
        idx: int,
        total_configs: int,
        description: str
    ) -> Dict[str, Any]:
        """执行单次Gemini分析（带详细重试日志）"""
        import google.generativeai as genai
        
        for attempt in range(1, self.max_retries + 1):
            try:
                if attempt == 1:
                    await self._log(log_callback, f"🎯 尝试分析 {idx}/{total_configs} ({description}) - 第 {attempt} 次")
                else:
                    await self._log(log_callback, f"🔄 重试分析 {idx}/{total_configs} ({description}) - 第 {attempt}/{self.max_retries} 次")
                
                model = genai.GenerativeModel(self.gemini_model)
                
                # 构建内容
                contents = [
                    {"role": "user", "parts": [{"text": prompt}]},
                    {"role": "user", "parts": [{"file_data": {"mime_type": "audio/mp3", "file_uri": file_uri}}]}
                ]
                
                response = await asyncio.wait_for(
                    asyncio.to_thread(
                        model.generate_content,
                        contents=contents,
                        generation_config=generation_config
                    ),
                    timeout=self.request_timeout
                )
                
                # 使用安全的文本提取方法
                analysis_text = self._extract_text_safely(response)
                
                # 检查分析结果质量
                if not analysis_text or analysis_text.startswith("❌"):
                    await self._log(log_callback, f"⚠️ 分析 {idx}/{total_configs} ({description}) 第 {attempt} 次获得了异常结果:")
                    await self._log(log_callback, f"📄 完整错误内容: {analysis_text}")
                    if attempt < self.max_retries:
                        wait_time = self.retry_delay * attempt
                        await self._log(log_callback, f"⏱️ 等待 {wait_time} 秒后重试...")
                        await asyncio.sleep(wait_time)
                        continue
                    else:
                        raise Exception(f"所有重试均产生异常结果: {analysis_text}")
                
                await self._log(log_callback, f"✅ 分析 {idx}/{total_configs} ({description}) 第 {attempt} 次成功!")
                return {
                    'analysis': analysis_text,
                    'attempt': attempt,
                    'token_usage': {
                        'prompt_tokens': response.usage_metadata.prompt_token_count if hasattr(response, 'usage_metadata') else 0,
                        'completion_tokens': response.usage_metadata.candidates_token_count if hasattr(response, 'usage_metadata') else 0,
                        'total_tokens': response.usage_metadata.total_token_count if hasattr(response, 'usage_metadata') else 0
                    }
                }
                
            except asyncio.TimeoutError:
                await self._log(log_callback, f"⏰ 分析 {idx}/{total_configs} ({description}) 第 {attempt} 次超时:")
                await self._log(log_callback, f"📄 超时详情: 请求时间超过 {self.request_timeout} 秒限制")
                if attempt < self.max_retries:
                    wait_time = self.retry_delay * attempt
                    await self._log(log_callback, f"⏱️ 等待 {wait_time} 秒后重试...")
                    await asyncio.sleep(wait_time)
                else:
                    await self._log(log_callback, f"❌ 分析 {idx}/{total_configs} ({description}) 经过 {self.max_retries} 次重试仍然超时，放弃")
                    raise Exception("分析请求超时")
                    
            except Exception as e:
                error_msg = str(e)
                await self._log(log_callback, f"💥 分析 {idx}/{total_configs} ({description}) 第 {attempt} 次出错:")
                await self._log(log_callback, f"📄 详细错误信息: {error_msg}")
                
                if attempt < self.max_retries:
                    wait_time = self.retry_delay * attempt
                    await self._log(log_callback, f"⏱️ 等待 {wait_time} 秒后重试...")
                    await asyncio.sleep(wait_time)
                else:
                    await self._log(log_callback, f"❌ 分析 {idx}/{total_configs} ({description}) 经过 {self.max_retries} 次重试仍然失败，放弃")
                    raise Exception(f"分析失败: {error_msg}")
    
    def _extract_text_safely(self, response) -> str:
        """安全提取Gemini响应文本，处理finish_reason=2等异常情况"""
        try:
            # 尝试直接访问text属性
            return response.text or ""
        except Exception as e:
            logger.warning(f"无法直接访问response.text: {e}")
            try:
                # 尝试从candidates中提取文本
                if hasattr(response, "candidates") and response.candidates:
                    candidate = response.candidates[0]
                    if hasattr(candidate, "content") and hasattr(candidate.content, "parts"):
                        parts = candidate.content.parts
                        texts = [p.text for p in parts if hasattr(p, "text")]
                        result = "\n".join(texts)
                        logger.info(f"从candidates提取到文本: {len(result)}字符")
                        return result
                    
                    # 检查finish_reason
                    if hasattr(candidate, "finish_reason"):
                        finish_reason = candidate.finish_reason
                        logger.warning(f"候选结果finish_reason: {finish_reason}")
                        if finish_reason == 2:
                            return "❌ 内容被安全过滤器阻止，请尝试调整输入内容或参数"
                        elif finish_reason == 3:
                            return "❌ 内容超出长度限制，请尝试减少输入内容或增加max_output_tokens"
                        elif finish_reason == 4:
                            return "❌ 其他原因导致生成停止"
                        
            except Exception as e2:
                logger.error(f"从candidates提取文本失败: {e2}")
            
            return f"❌ 无法提取响应文本: {str(e)}"
    
    async def _analyze_with_gemini(self, audio_file: str, prompt: str) -> Dict[str, Any]:
        """使用Gemini进行单次分析（兼容模式）"""
        if len(self.batch_configs) > 0:
            # 使用第一个配置进行单次分析
            config_item = self.batch_configs[0]
            batch_result = await self._batch_analyze_with_gemini(audio_file, prompt)
            
            if batch_result['batch_results']:
                first_result = batch_result['batch_results'][0]
                return first_result['result']
        
        # 回退到简单分析
        return await self._simple_gemini_analysis(audio_file, prompt)
    
    async def _simple_gemini_analysis(self, audio_file: str, prompt: str) -> Dict[str, Any]:
        """简单的Gemini分析（无批量功能）"""
        import google.generativeai as genai
        from pathlib import Path
        
        genai.configure(api_key=self.gemini_api_key)
        await self._setup_proxy()
        
        try:
            audio_path = Path(audio_file)
            with open(audio_path, 'rb') as f:
                audio_data = f.read()
            
            model = genai.GenerativeModel(self.gemini_model)
            
            response = await asyncio.wait_for(
                asyncio.to_thread(
                    model.generate_content,
                    contents=[
                        {"role": "user", "parts": [{"text": prompt}]},
                        {"role": "user", "parts": [{"audio": audio_data}]}
                    ],
                    generation_config={
                        "temperature": 0.7,
                        "top_p": 0.8,
                        "top_k": 40,
                        "max_output_tokens": 8192,
                    }
                ),
                timeout=self.request_timeout
            )
            
            # 使用安全的文本提取方法
            analysis_text = self._extract_text_safely(response)
            
            return {
                "model": self.gemini_model,
                "api_configured": True,
                "analysis": analysis_text,
                "prompt_length": len(prompt),
                "audio_file": audio_file,
                "token_usage": {
                    "prompt_tokens": response.usage_metadata.prompt_token_count if hasattr(response, 'usage_metadata') else 0,
                    "completion_tokens": response.usage_metadata.candidates_token_count if hasattr(response, 'usage_metadata') else 0,
                    "total_tokens": response.usage_metadata.total_token_count if hasattr(response, 'usage_metadata') else 0
                }
            }
            
        finally:
            await self._restore_proxy()
    
    async def _setup_proxy(self):
        """设置代理环境变量"""
        self._orig_http_proxy = os.environ.get("http_proxy")
        self._orig_https_proxy = os.environ.get("https_proxy")
        
        if self.proxy_config:
            proxy_url = self.proxy_config
            if isinstance(self.proxy_config, dict):
                proxy_url = self.proxy_config.get('http') or self.proxy_config.get('https', '')
            
            if proxy_url:
                os.environ["http_proxy"] = proxy_url
                os.environ["https_proxy"] = proxy_url
                logger.debug(f"已设置代理: {proxy_url}")
    
    async def _restore_proxy(self):
        """恢复代理环境变量"""
        if hasattr(self, '_orig_http_proxy'):
            if self._orig_http_proxy is not None:
                os.environ["http_proxy"] = self._orig_http_proxy
            else:
                os.environ.pop("http_proxy", None)
        
        if hasattr(self, '_orig_https_proxy'):
            if self._orig_https_proxy is not None:
                os.environ["https_proxy"] = self._orig_https_proxy
            else:
                os.environ.pop("https_proxy", None)
        
        logger.debug("已恢复代理环境变量")
    
    async def _analyze_with_openai(self, audio_file: str, prompt: str) -> Dict[str, Any]:
        """使用OpenAI进行分析"""
        try:
            from openai import AsyncOpenAI
            import httpx
            from pathlib import Path
            
            # 配置代理
            http_client = None
            if self.proxy_config:
                proxy_url = self.proxy_config
                if isinstance(self.proxy_config, dict):
                    proxy_url = self.proxy_config.get('http') or self.proxy_config.get('https', '')
                
                http_client = httpx.AsyncClient(
                    proxies=proxy_url,
                    timeout=self.request_timeout
                )
            
            # 创建客户端
            client_kwargs = {
                "api_key": self.openai_api_key,
                "timeout": self.request_timeout
            }
            
            if self.openai_base_url:
                client_kwargs["base_url"] = self.openai_base_url
                
            if http_client:
                client_kwargs["http_client"] = http_client
                
            client = AsyncOpenAI(**client_kwargs)
            
            # 音频转录（如果有音频文件）
            transcript_text = ""
            audio_path = Path(audio_file)
            if audio_path.exists() and audio_path.stat().st_size > 0:
                try:
                    with open(audio_path, "rb") as audio_fp:
                        transcript_response = await client.audio.transcriptions.create(
                            model="whisper-1",
                            file=audio_fp,
                            language="zh",
                            response_format="text",
                            temperature=0.0
                        )
                    transcript_text = transcript_response if isinstance(transcript_response, str) else transcript_response.text
                except Exception as e:
                    logger.warning(f"音频转录失败，继续仅分析弹幕: {e}")
                    transcript_text = ""
            
            # 构建完整提示词
            full_prompt = prompt
            if transcript_text.strip():
                full_prompt += f"\n\n音频转录内容:\n{transcript_text}"
            
            # 文本分析
            response = await client.chat.completions.create(
                model=self.openai_model,
                messages=[
                    {
                        "role": "system", 
                        "content": "你是一个专业的直播内容分析助手。请分析提供的音频转录和弹幕内容。"
                    },
                    {
                        "role": "user", 
                        "content": full_prompt
                    }
                ],
                temperature=0.7,
                max_tokens=8192,  # 增加到8K tokens，支持更详细的分析
                top_p=0.9,
                frequency_penalty=0.0,
                presence_penalty=0.0
            )
            
            analysis_result = response.choices[0].message.content
            
            return {
                "model": self.openai_model,
                "base_url": self.openai_base_url,
                "api_configured": True,
                "analysis": analysis_result,
                "transcript": transcript_text,
                "prompt_length": len(full_prompt),
                "audio_file": audio_file,
                "token_usage": {
                    "prompt_tokens": response.usage.prompt_tokens if response.usage else 0,
                    "completion_tokens": response.usage.completion_tokens if response.usage else 0,
                    "total_tokens": response.usage.total_tokens if response.usage else 0
                }
            }
            
        except Exception as e:
            logger.error(f"OpenAI分析失败: {e}")
            raise Exception(f"OpenAI API调用失败: {str(e)}")
        finally:
            if http_client:
                await http_client.aclose()
    
    def _get_default_system_prompt(self) -> str:
        """获取默认系统提示词"""
        return """你是一名专业的直播内容分析助手。请根据提供的音频转录和直播间弹幕进行多层次、多角度的分析，并给出详细、结构化的中文回答。

请分析这段直播内容，提取以下信息：

1. **概述**：简要描述主要内容（2-3句话）

2. **关键事件与时间戳**：列出主要事件并给出 MM:SS 时间戳

3. **说话人/声音主体**：识别不同说话人或声音主体（如主播、嘉宾、背景音乐、环境音等）

4. **情绪分析**：分析主播/嘉宾情绪变化及原因

5. **观众互动分析**：
   - 弹幕热度和参与度
   - 观众主要反应和情绪
   - 有趣或有价值的观众评论
   - 礼物互动情况

6. **内容质量评估**：
   - 主要话题的深度和价值
   - 信息密度和知识含量
   - 娱乐性和互动性

7. **值得记录的精彩片段**：给出高能或有趣的片段开始和结束的时间点，以及该片段的小标题（用于视频切片的，应保持一定的趣味性）

8. **总结建议**：对内容的整体评价和改进建议

注意事项：
- 时间戳都以音频内容时间为准，弹幕时间仅供参考
- 保持客观和专业的分析态度
- 关注内容的实用价值和娱乐价值
- 识别可能的商业价值点（如适合做切片的内容）"""
    
    async def _read_file_async(self, file_path: str) -> str:
        """异步读取文件"""
        def _read():
            with open(file_path, 'r', encoding='utf-8') as f:
                return f.read()
        
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, _read)
    
    async def _progress(self, callback: Optional[callable], progress: int, message: str):
        """更新进度"""
        if callback:
            await callback(progress, message)
    
    async def _log(self, callback: Optional[callable], message: str):
        """记录日志"""
        if callback:
            await callback(message)
        logger.info(message) 