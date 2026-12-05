# pairwise-print-preview-paging

## 领域

应用开发

## 主题

打印预览与分页

## 说明

分页按行高、表头按页重复、页码按物理页。

## 目录

- `web/__init__.py`
- `web/printpage.py`：15 个待实现函数，当前全部抛出 `NotImplementedError`
- `tests/test_printpage.py`：15 个参数化用例
- `conftest.py`：把仓库根目录加入 `sys.path`

## 运行

```bash
python -m pytest -q
```

初始状态：15 个用例全部失败。
