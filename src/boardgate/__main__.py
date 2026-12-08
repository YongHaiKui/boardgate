"""允许 `python -m boardgate` 直接当 CLI 用，省掉 PATH 安装。"""

from .cli import main

raise SystemExit(main())
