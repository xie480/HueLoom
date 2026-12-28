"""作品目录布局：兼容平铺历史数据，新任务分离图像和元数据。"""

from pathlib import Path

IMAGE_DIR = "images"
METADATA_DIR = "metadata"


def child_directory(parent, name):
    """拒绝将新子目录定位至链接、其他目录或非目录文件。"""
    base = Path(parent).resolve()
    child = base / name
    if (child.resolve() != child or child.is_symlink()
            or getattr(child, "is_junction", lambda: False)()
            or (child.exists() and not child.is_dir())):
        raise ValueError("作品子目录不安全")
    return child


def metadata_directory(works, image_folder):
    """根据实际图片目录定位元数据；历史平铺仍可访问。"""
    base = Path(works).resolve()
    folder = Path(image_folder).resolve()
    relative = folder.relative_to(base)
    if len(relative.parts) >= 3 and folder.name == IMAGE_DIR:
        return child_directory(folder.parent, METADATA_DIR)
    return folder
