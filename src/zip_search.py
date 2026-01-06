import zipfile
import io
import os
import tempfile
from pathlib import Path
from typing import List, Dict, Generator, Optional, Union
import mimetypes


class ZipSearcher:
    """Zip文件搜索器，支持嵌套zip文件搜索"""

    def __init__(self, max_depth: int = 10):
        self.max_depth = max_depth
        mimetypes.init()

    def search_in_zip(
            self,
            zip_path: Union[str, Path],
            search_term: str,
            case_sensitive: bool = False
    ) -> List[Dict]:
        """
        在zip文件中搜索内容

        Args:
            zip_path: zip文件路径
            search_term: 搜索关键词
            case_sensitive: 是否区分大小写

        Returns:
            包含搜索结果的字典列表
        """
        results = []
        zip_path = Path(zip_path)

        if not zip_path.exists():
            return [{"error": f"文件不存在: {zip_path}"}]

        self._search_recursive(
            zip_file=zip_path,
            search_term=search_term,
            case_sensitive=case_sensitive,
            current_path=str(zip_path.name),
            depth=0,
            results=results
        )

        return results

    def _search_recursive(
            self,
            zip_file: Union[str, Path, zipfile.ZipFile],
            search_term: str,
            case_sensitive: bool,
            current_path: str,
            depth: int,
            results: List[Dict]
    ):
        """递归搜索zip文件内容"""
        if depth > self.max_depth:
            results.append({
                "error": f"达到最大递归深度 {self.max_depth}: {current_path}"
            })
            return

        try:
            # 如果传入的是路径，打开zip文件
            if isinstance(zip_file, (str, Path)):
                with zipfile.ZipFile(zip_file, 'r') as zf:
                    self._process_zip(
                        zf, search_term, case_sensitive,
                        current_path, depth, results
                    )
            else:
                # 已经打开的zip文件对象
                self._process_zip(
                    zip_file, search_term, case_sensitive,
                    current_path, depth, results
                )
        except zipfile.BadZipFile:
            results.append({
                "error": f"损坏的zip文件: {current_path}"
            })
        except Exception as e:
            results.append({
                "error": f"处理文件时出错 {current_path}: {str(e)}"
            })

    def _process_zip(
            self,
            zf: zipfile.ZipFile,
            search_term: str,
            case_sensitive: bool,
            current_path: str,
            depth: int,
            results: List[Dict]
    ):
        """处理单个zip文件"""
        search_term_lower = search_term.lower() if not case_sensitive else None

        for file_info in zf.infolist():
            # 跳过目录
            if file_info.filename.endswith('/'):
                continue

            file_path = f"{current_path}/{file_info.filename}"

            # 检查文件扩展名
            file_ext = os.path.splitext(file_info.filename)[1].lower()

            # 如果是嵌套的zip文件
            if file_ext in ['.zip', '.jar', '.war', '.ear']:
                try:
                    # 从当前zip中提取嵌套的zip文件到内存
                    with zf.open(file_info) as nested_file:
                        nested_data = nested_file.read()

                    # 在内存中创建临时zip文件对象
                    with io.BytesIO(nested_data) as temp_buffer:
                        with zipfile.ZipFile(temp_buffer, 'r') as nested_zip:
                            self._search_recursive(
                                nested_zip,
                                search_term,
                                case_sensitive,
                                file_path,
                                depth + 1,
                                results
                            )
                except Exception as e:
                    results.append({
                        "type": "nested_zip_error",
                        "path": file_path,
                        "error": str(e)
                    })

            # 搜索文本文件内容
            elif self._is_text_file(file_info.filename):
                try:
                    with zf.open(file_info) as file:
                        content = file.read().decode('utf-8', errors='ignore')

                        # 搜索内容
                        found = False
                        lines = []

                        for i, line in enumerate(content.splitlines(), 1):
                            if case_sensitive:
                                if search_term in line:
                                    found = True
                                    lines.append((i, line))
                            else:
                                if search_term_lower in line.lower():
                                    found = True
                                    lines.append((i, line))

                        if found:
                            results.append({
                                "type": "text_file",
                                "path": file_path,
                                "filename": file_info.filename,
                                "size": file_info.file_size,
                                "compressed_size": file_info.compress_size,
                                "line_count": len(lines),
                                "matches": [
                                    {"line": line_num, "content": content[:200]}
                                    for line_num, content in lines[:10]  # 只显示前10个匹配
                                ],
                                "total_matches": len(lines)
                            })
                except Exception:
                    # 如果无法作为文本读取，跳过
                    pass

    def _is_text_file(self, filename: str) -> bool:
        """判断文件是否为文本文件"""
        text_extensions = [
            '.txt', '.csv', '.json', '.xml', '.html', '.htm',
            '.js', '.css', '.py', '.java', '.cpp', '.c', '.h',
            '.md', '.yml', '.yaml', '.properties', '.ini', '.cfg',
            '.sql', '.sh', '.bat', '.ps1', '.log'
        ]

        file_ext = os.path.splitext(filename)[1].lower()
        if file_ext in text_extensions:
            return True

        # 通过MIME类型判断
        mime_type, _ = mimetypes.guess_type(filename)
        if mime_type and mime_type.startswith('text/'):
            return True

        return False

    def list_zip_contents(
            self,
            zip_path: Union[str, Path],
            recursive: bool = False
    ) -> List[Dict]:
        """列出zip文件内容，可选递归"""
        contents = []
        zip_path = Path(zip_path)

        if not zip_path.exists():
            return [{"error": f"文件不存在: {zip_path}"}]

        self._list_recursive(
            zip_file=zip_path,
            current_path=str(zip_path.name),
            depth=0,
            contents=contents,
            recursive=recursive
        )

        return contents

    def _list_recursive(
            self,
            zip_file: Union[str, Path, zipfile.ZipFile],
            current_path: str,
            depth: int,
            contents: List[Dict],
            recursive: bool
    ):
        """递归列出zip内容"""
        try:
            if isinstance(zip_file, (str, Path)):
                with zipfile.ZipFile(zip_file, 'r') as zf:
                    self._process_listing(zf, current_path, depth, contents, recursive)
            else:
                self._process_listing(zip_file, current_path, depth, contents, recursive)
        except Exception as e:
            contents.append({
                "type": "error",
                "path": current_path,
                "error": str(e)
            })

    def _process_listing(
            self,
            zf: zipfile.ZipFile,
            current_path: str,
            depth: int,
            contents: List[Dict],
            recursive: bool
    ):
        """处理单个zip文件的内容列表"""
        for file_info in zf.infolist():
            is_dir = file_info.filename.endswith('/')
            file_path = f"{current_path}/{file_info.filename}"

            item = {
                "type": "directory" if is_dir else "file",
                "path": file_path,
                "name": file_info.filename,
                "size": 0 if is_dir else file_info.file_size,
                "compressed_size": 0 if is_dir else file_info.compress_size,
                "depth": depth
            }

            contents.append(item)

            # 如果是嵌套的zip文件且需要递归
            if not is_dir and recursive:
                file_ext = os.path.splitext(file_info.filename)[1].lower()
                if file_ext in ['.zip', '.jar', '.war', '.ear']:
                    try:
                        with zf.open(file_info) as nested_file:
                            nested_data = nested_file.read()

                        with io.BytesIO(nested_data) as temp_buffer:
                            with zipfile.ZipFile(temp_buffer, 'r') as nested_zip:
                                self._list_recursive(
                                    nested_zip,
                                    file_path,
                                    depth + 1,
                                    contents,
                                    recursive
                                )
                    except Exception:
                        pass