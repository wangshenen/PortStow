"""
PortStow 独立教学演示服务（无需启动原来的 main.py，独立监听 8002 端口）
直接运行即可打开三系统新手教学演示中心，终端打印全部可点击直达网址，无需手动输入。

用法：
    python demo_server.py
或双击：
    run_demo.bat
"""
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

from app.api.v1.portstow_router import router as portstow_router
from app.api.v1.router import router as api_v1_router
from app.core.config import STATIC_DIR
from app.core.database import init_system_tables

DEMO_HOST = "127.0.0.1"
DEMO_PORT = 8002

app = FastAPI(
    title="PortStow · 独立教学演示服务 (Demo Edition)",
    description="独立运行的 PortStow 三系统新手教学与教师汇报演示平台，无需启动原主服务",
    version="1.1.0-demo",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    return JSONResponse(status_code=500, content={"detail": f"服务器内部异常: {str(exc)}"})


@app.on_event("startup")
def on_startup():
    init_system_tables()
    base = f"http://{DEMO_HOST}:{DEMO_PORT}"
    print("\n" + "=" * 72)
    print("  PortStow 独立新手教学演示服务已启动（无需启动原 8001 服务）")
    print("=" * 72)
    print(f"  [推荐 · 三系统演示总控台]  {base}/")
    print(f"  [直达 · 新版 Studio 教程]  {base}/demo/studio")
    print(f"  [直达 · 原 TOS 后台教程 ]  {base}/demo/tos")
    print(f"  [直达 · 旧版 3D 系统教程]  {base}/demo/legacy")
    print("=" * 72 + "\n", flush=True)


app.include_router(api_v1_router)
app.include_router(portstow_router)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# 根路径直接进入三系统教学演示总控台，免手动输入 /demo
@app.get("/", include_in_schema=False)
@app.get("/demo", include_in_schema=False)
def serve_demo_hub():
    return FileResponse(str(STATIC_DIR / "demo_hub.html"))


@app.get("/studio", include_in_schema=False)
def serve_studio_app():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/tos", include_in_schema=False)
def serve_tos_admin():
    return FileResponse(str(STATIC_DIR / "tos_admin.html"))


@app.get("/legacy", include_in_schema=False)
def serve_legacy_app():
    return FileResponse(str(STATIC_DIR / "index_legacy.html"))


# 免手动输 ?demo=1 的直达教学演示短链
@app.get("/demo/studio", include_in_schema=False)
def redirect_demo_studio():
    return RedirectResponse(url="/studio?demo=1")


@app.get("/demo/tos", include_in_schema=False)
def redirect_demo_tos():
    return RedirectResponse(url="/tos?demo=1")


@app.get("/demo/legacy", include_in_schema=False)
def redirect_demo_legacy():
    return RedirectResponse(url="/legacy?demo=1")


if __name__ == "__main__":
    uvicorn.run("demo_server:app", host=DEMO_HOST, port=DEMO_PORT, reload=True)
