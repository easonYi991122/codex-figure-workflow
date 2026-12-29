#!/bin/sh
cd "$(dirname "$0")" || exit 1
python3 tools/fig.py serve
printf '按回车关闭 / Press Enter to close'; read -r _
