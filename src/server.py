#!/usr/bin/env python3
"""
Zip搜索MCP服务器
支持在zip文件中递归搜索内容，包括嵌套的zip文件
"""

import sys
import json
from pathlib import Path
from typing import Any, Dict, List
from mcp.server import Server, NotificationOptions
from mcp.server.models import InitializationOptions
import mcp.server.stdio
from mcp.types import Tool, TextContent, ImageContent

from zip_search import ZipSearcher


class ZipSearchServer:
    """Zip搜索MCP服务器"""

    def __init__(self):
        self.server = Server("zip-search-server")
        self.searcher = ZipSearcher()

        # 注册工具
        self.server.list_tools()(self.list_tools)
        self.server.call_tool()(self.call_tool)

    async def list_tools(self) -> List[Tool]:
        """列出可用的工具"""
        return [
            Tool(
                name="search_in_zip",
                description="在zip文件中搜索文本内容（支持嵌套zip文件）",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "zip_path": {
                            "type": "string",
                            "description": "要搜索的zip文件路径"
                        },
                        "search_term": {
                            "type": "string",
                            "description": "要搜索的关键词"
                        },
                        "case_sensitive": {
                            "type": "boolean",
                            "description": "是否区分大小写，默认为False",
                            "default": False
                        }
                    },
                    "required": ["zip_path", "search_term"]
                }
            ),
            Tool(
                name="list_zip_contents",
                description="列出zip文件内容（可选递归列出嵌套zip）",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "zip_path": {
                            "type": "string",
                            "description": "zip文件路径"
                        },
                        "recursive": {
                            "type": "boolean",
                            "description": "是否递归列出嵌套zip内容，默认为False",
                            "default": False
                        }
                    },
                    "required": ["zip_path"]
                }
            ),
            Tool(
                name="extract_from_zip",
                description="从zip文件中提取特定文件",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "zip_path": {
                            "type": "string",
                            "description": "zip文件路径"
                        },
                        "file_path": {
                            "type": "string",
                            "description": "要提取的文件在zip中的路径"
                        },
                        "output_dir": {
                            "type": "string",
                            "description": "输出目录，默认为当前目录"
                        }
                    },
                    "required": ["zip_path", "file_path"]
                }
            ),
            Tool(
                name="health_check",
                description="检查服务器健康状态",
                inputSchema={
                    "type": "object",
                    "properties": {}
                }
            )
        ]

    async def call_tool(self, name: str, arguments: Dict[str, Any]) -> List[TextContent]:
        """处理工具调用"""

        if name == "search_in_zip":
            return await self.handle_search(arguments)
        elif name == "list_zip_contents":
            return await self.handle_list_contents(arguments)
        elif name == "extract_from_zip":
            return await self.handle_extract(arguments)
        elif name == "health_check":
            return await self.handle_health_check()
        else:
            return [TextContent(
                type="text",
                text=f"未知工具: {name}"
            )]

    async def handle_search(self, arguments: Dict[str, Any]) -> List[TextContent]:
        """处理搜索请求"""
        try:
            zip_path = arguments["zip_path"]
            search_term = arguments["search_term"]
            case_sensitive = arguments.get("case_sensitive", False)

            # 验证文件存在
            if not Path(zip_path).exists():
                return [TextContent(
                    type="text",
                    text=f"错误: 文件不存在: {zip_path}"
                )]

            # 执行搜索
            results = self.searcher.search_in_zip(
                zip_path=zip_path,
                search_term=search_term,
                case_sensitive=case_sensitive
            )

            # 格式化结果
            if not results:
                return [TextContent(
                    type="text",
                    text=f"在 {zip_path} 中未找到 '{search_term}'"
                )]

            # 检查是否有错误
            errors = [r for r in results if "error" in r]
            if errors and len(errors) == len(results):
                error_text = "\n".join([f"- {r['error']}" for r in errors])
                return [TextContent(
                    type="text",
                    text=f"搜索时发生错误:\n{error_text}"
                )]

            # 过滤掉错误结果
            valid_results = [r for r in results if "error" not in r]

            # 生成报告
            report_lines = [f"在 '{zip_path}' 中搜索 '{search_term}' 的结果:\n"]
            report_lines.append(f"找到 {len(valid_results)} 个匹配的文件:\n")

            for i, result in enumerate(valid_results, 1):
                report_lines.append(f"{i}. 文件: {result['path']}")
                report_lines.append(f"   大小: {result['size']} 字节 (压缩: {result['compressed_size']} 字节)")
                report_lines.append(f"   匹配行数: {result['total_matches']}")

                if result.get('matches'):
                    report_lines.append("   前几个匹配:")
                    for match in result['matches']:
                        content_preview = match['content'].replace('\n', ' ').strip()
                        report_lines.append(f"     第 {match['line']} 行: {content_preview}")
                report_lines.append("")

            # 如果有错误，添加到报告末尾
            if errors:
                report_lines.append(f"\n注意: 处理 {len(errors)} 个文件时发生错误:")
                for error in errors[:5]:  # 只显示前5个错误
                    report_lines.append(f"  - {error['error']}")
                if len(errors) > 5:
                    report_lines.append(f"  ... 还有 {len(errors) - 5} 个错误")

            return [TextContent(
                type="text",
                text="\n".join(report_lines)
            )]

        except Exception as e:
            return [TextContent(
                type="text",
                text=f"搜索时发生错误: {str(e)}"
            )]

    async def handle_list_contents(self, arguments: Dict[str, Any]) -> List[TextContent]:
        """处理列出zip内容请求"""
        try:
            zip_path = arguments["zip_path"]
            recursive = arguments.get("recursive", False)

            if not Path(zip_path).exists():
                return [TextContent(
                    type="text",
                    text=f"错误: 文件不存在: {zip_path}"
                )]

            contents = self.searcher.list_zip_contents(
                zip_path=zip_path,
                recursive=recursive
            )

            # 格式化输出
            report_lines = [f"'{zip_path}' 的内容{'（递归）' if recursive else ''}:\n"]

            # 按类型分组
            files = [c for c in contents if c.get("type") == "file"]
            dirs = [c for c in contents if c.get("type") == "directory"]
            errors = [c for c in contents if c.get("type") == "error"]

            if dirs:
                report_lines.append(f"目录 ({len(dirs)} 个):")
                for d in dirs:
                    indent = "  " * d.get("depth", 0)
                    report_lines.append(f"{indent}📁 {d['name']}")
                report_lines.append("")

            if files:
                report_lines.append(f"文件 ({len(files)} 个):")
                for f in files:
                    indent = "  " * f.get("depth", 0)
                    size_str = f" ({f['size']:,} 字节)" if f['size'] > 0 else ""
                    report_lines.append(f"{indent}📄 {f['name']}{size_str}")

            if errors:
                report_lines.append(f"\n错误 ({len(errors)} 个):")
                for e in errors:
                    report_lines.append(f"  ❌ {e['error']}")

            return [TextContent(
                type="text",
                text="\n".join(report_lines)
            )]

        except Exception as e:
            return [TextContent(
                type="text",
                text=f"列出内容时发生错误: {str(e)}"
            )]

    async def handle_extract(self, arguments: Dict[str, Any]) -> List[TextContent]:
        """处理提取文件请求"""
        try:
            import zipfile
            import shutil

            zip_path = arguments["zip_path"]
            file_path = arguments["file_path"]
            output_dir = arguments.get("output_dir", ".")

            # 验证文件存在
            if not Path(zip_path).exists():
                return [TextContent(
                    type="text",
                    text=f"错误: zip文件不存在: {zip_path}"
                )]

            # 创建输出目录
            output_path = Path(output_dir)
            output_path.mkdir(parents=True, exist_ok=True)

            # 打开zip文件
            with zipfile.ZipFile(zip_path, 'r') as zf:
                # 检查文件是否存在
                if file_path not in zf.namelist():
                    # 尝试查找类似的文件
                    similar = [name for name in zf.namelist() if file_path in name]
                    if similar:
                        similar_list = "\n".join([f"  - {name}" for name in similar[:5]])
                        return [TextContent(
                            type="text",
                            text=f"未找到精确匹配 '{file_path}'，但找到以下相似文件:\n{similar_list}"
                        )]
                    else:
                        return [TextContent(
                            type="text",
                            text=f"错误: 文件 '{file_path}' 不在zip文件中"
                        )]

                # 提取文件
                zf.extract(file_path, output_dir)

                # 获取提取文件的完整路径
                extracted_path = output_path / file_path

                return [TextContent(
                    type="text",
                    text=f"成功提取文件到: {extracted_path}"
                )]

        except Exception as e:
            return [TextContent(
                type="text",
                text=f"提取文件时发生错误: {str(e)}"
            )]

    async def handle_health_check(self) -> List[TextContent]:
        """健康检查"""
        return [TextContent(
            type="text",
            text="✅ Zip搜索MCP服务器运行正常\n"
                 "可用工具:\n"
                 "  • search_in_zip - 在zip文件中搜索文本\n"
                 "  • list_zip_contents - 列出zip内容\n"
                 "  • extract_from_zip - 提取zip中的文件\n"
        )]

    async def run(self):
        """运行服务器"""
        async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
            await self.server.run(
                read_stream,
                write_stream,
                InitializationOptions(
                    server_name="zip-search-server",
                    server_version="1.0.0",
                    capabilities=self.server.get_capabilities(
                        notification_options=NotificationOptions(),
                        experimental_capabilities={},
                    )
                )
            )


async def main():
    """主函数"""
    server = ZipSearchServer()
    await server.run()


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())