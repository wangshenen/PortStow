from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
import uvicorn
from app.api.v1.router import router as api_v1_router
from app.api.v1.portstow_router import router as portstow_router
from app.core.config import STATIC_DIR
from app.core.database import init_system_tables

app = FastAPI(
    title="PortStow · 自动化集装箱码头智能配载与TOS决策平台 API",
    description="融合 TOS 船舶档案/RBAC权限审计与 BERTHPLAN 40ft 智能配载/3D数字孪生的统一后端",
    version="1.1.0",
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
    print("\n" + "=" * 68)
    print("  PortStow 服务已启动 · 可直接 Ctrl+点击以下教学演示网址：")
    print("  [三系统教学演示总控台]  http://127.0.0.1:8001/demo")
    print("  [新版 Studio 新手教程]  http://127.0.0.1:8001/demo/studio")
    print("  [原 TOS 后台新手教程 ]  http://127.0.0.1:8001/demo/tos")
    print("  [旧版 3D 工作台教程  ]  http://127.0.0.1:8001/demo/legacy")
    print("=" * 68 + "\n", flush=True)


app.include_router(api_v1_router)
app.include_router(portstow_router)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
@app.get("/studio", include_in_schema=False)
def serve_web_app():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/legacy", include_in_schema=False)
def serve_legacy_app():
    return FileResponse(str(STATIC_DIR / "index_legacy.html"))


@app.get("/tos", include_in_schema=False)
def serve_tos_admin():
    return FileResponse(str(STATIC_DIR / "tos_admin.html"))


@app.get("/demo", include_in_schema=False)
def serve_demo_hub():
    return FileResponse(str(STATIC_DIR / "demo_hub.html"))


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
    uvicorn.run("main:app", host="127.0.0.1", port=8001, reload=True)
