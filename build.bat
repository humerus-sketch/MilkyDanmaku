@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================
echo   Milky弹幕姬 - 打包脚本 (PyInstaller)
echo   Milky弾幕姫 - ビルドスクリプト
echo ============================================

where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 未找到 python，请先安装 Python 3.10+ 并加入 PATH
    echo [エラー] python が見つかりません。Python 3.10+ をインストールしてください
    pause
    exit /b 1
)

echo.
echo [1/4] 安装运行依赖 / 依存関係をインストール...
python -m pip install -r requirements.txt || goto :error
python -m pip install pyinstaller || goto :error

echo.
echo [2/4] 生成图标 / アイコンを生成...
python tools\make_icon.py || goto :error

echo.
echo [3/4] 开始打包 / ビルド中（首次约 1-3 分钟）...
python -m PyInstaller --noconfirm --clean milky_danmaku.spec || goto :error

echo.
echo [4/4] 完成 / 完了
echo      dist\MilkyDanmaku\MilkyDanmaku.exe
echo.
echo 提示：整个 dist\MilkyDanmaku 文件夹一起复制给他人使用
echo ヒント：dist\MilkyDanmaku フォルダごと配布してください
pause
exit /b 0

:error
echo.
echo [失败] 打包过程中出现错误，请查看上方日志
echo [失敗] ビルド中にエラーが発生しました。上のログを確認してください
pause
exit /b 1
