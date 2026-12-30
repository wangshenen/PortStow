import sqlite3
from contextlib import contextmanager
from app.core.config import DB_PATH


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_session():
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_system_tables():
    from app.core.security import hash_password

    with db_session() as conn:
        conn.execute(
            '''
            CREATE TABLE IF NOT EXISTS "sys_user" (
                "user_id" TEXT NOT NULL PRIMARY KEY,
                "username" TEXT NOT NULL UNIQUE,
                "full_name" TEXT NOT NULL,
                "password_hash" TEXT NOT NULL,
                "role" TEXT NOT NULL DEFAULT 'DISPATCHER' CHECK (role IN ('ADMIN','DISPATCHER','VIEWER')),
                "department" TEXT NOT NULL DEFAULT '船舶配载中心',
                "is_active" INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
                "created_at" TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            '''
        )
        conn.execute(
            '''
            CREATE TABLE IF NOT EXISTS "sys_audit_log" (
                "log_id" INTEGER PRIMARY KEY AUTOINCREMENT,
                "username" TEXT NOT NULL,
                "role" TEXT NOT NULL,
                "action" TEXT NOT NULL,
                "target_table" TEXT NOT NULL,
                "record_key" TEXT NOT NULL,
                "detail" TEXT,
                "created_at" TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            '''
        )
        # 实船配载在箱表（支撑 2D 船图可视化拖拽换位、跨甲板/舱内调箱及合规校验）
        conn.execute(
            '''
            CREATE TABLE IF NOT EXISTS "stowage_plan" (
                "plan_id" TEXT NOT NULL PRIMARY KEY,
                "vessel_id" TEXT NOT NULL,
                "slot_id" TEXT NOT NULL UNIQUE,
                "container_no" TEXT NOT NULL,
                "size_type_code" TEXT NOT NULL DEFAULT '22G1',
                "gross_weight_t" REAL NOT NULL DEFAULT 18.5,
                "pod_code" TEXT NOT NULL DEFAULT 'SGSIN',
                "cargo_type" TEXT NOT NULL DEFAULT 'GP' CHECK (cargo_type IN ('GP','RF','DG','OOG','OT','FR')),
                "updated_at" TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                "updated_by" TEXT NOT NULL DEFAULT 'system',
                CONSTRAINT "fk_stowage_vessel" FOREIGN KEY (vessel_id) REFERENCES vessel(vessel_id) ON DELETE CASCADE,
                CONSTRAINT "fk_stowage_slot" FOREIGN KEY (slot_id) REFERENCES vessel_slot(slot_id) ON DELETE CASCADE
            );
            '''
        )
        existing = conn.execute("SELECT COUNT(1) AS cnt FROM sys_user").fetchone()["cnt"]
        if existing == 0:
            users = [
                ("u-admin-001", "admin", "张海峰（系统管理员）", hash_password("Admin@123"), "ADMIN", "信息中心", 1),
                ("u-disp-002", "dispatcher", "李航（高级配载师）", hash_password("Disp@123"), "DISPATCHER", "船舶配载部", 1),
                ("u-view-003", "viewer", "王港（码头值班员）", hash_password("View@123"), "VIEWER", "泊位调度室", 1),
            ]
            conn.executemany(
                '''
                INSERT INTO sys_user (user_id, username, full_name, password_hash, role, department, is_active)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ''',
                users,
            )

        # PortStow 40ft 堆场箱单表与配载方案快照表
        conn.execute(
            '''
            CREATE TABLE IF NOT EXISTS "portstow_container" (
                "container_no" TEXT NOT NULL PRIMARY KEY,
                "vessel_id" TEXT NOT NULL,
                "weight_t" REAL NOT NULL,
                "size_ft" INTEGER NOT NULL DEFAULT 40 CHECK (size_ft = 40),
                "pod" TEXT NOT NULL DEFAULT 'SGP',
                "cargo_type" TEXT NOT NULL DEFAULT 'GP' CHECK (cargo_type IN ('GP','RF','DG')),
                "dg_class" TEXT,
                "yard_pos" TEXT NOT NULL,
                "weight_level" INTEGER,
                CONSTRAINT "fk_ps_ctn_vessel" FOREIGN KEY (vessel_id) REFERENCES vessel(vessel_id) ON DELETE CASCADE
            );
            '''
        )
        conn.execute(
            '''
            CREATE TABLE IF NOT EXISTS "portstow_plan_snapshot" (
                "plan_id" TEXT NOT NULL PRIMARY KEY,
                "vessel_id" TEXT NOT NULL,
                "plan_name" TEXT NOT NULL,
                "algorithm" TEXT NOT NULL DEFAULT 'MANUAL',
                "voyage" TEXT NOT NULL DEFAULT 'MV20261127',
                "loaded_count" INTEGER NOT NULL DEFAULT 0,
                "zone_json" TEXT NOT NULL DEFAULT '{}',
                "plan_cfg_json" TEXT NOT NULL DEFAULT '{}',
                "slot_assign_json" TEXT NOT NULL DEFAULT '[]',
                "metrics_json" TEXT NOT NULL DEFAULT '{}',
                "created_at" TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                "created_by" TEXT NOT NULL DEFAULT 'system',
                CONSTRAINT "fk_ps_snap_vessel" FOREIGN KEY (vessel_id) REFERENCES vessel(vessel_id) ON DELETE CASCADE
            );
            '''
        )
        conn.execute(
            '''
            CREATE TABLE IF NOT EXISTS "portstow_hf_eval" (
                "id" INTEGER PRIMARY KEY AUTOINCREMENT,
                "participant_code" TEXT NOT NULL,
                "exp_group" TEXT NOT NULL CHECK (exp_group IN ('A_manual','B_ai_assisted')),
                "task_duration_sec" REAL NOT NULL DEFAULT 0.0,
                "manual_moves" INTEGER NOT NULL DEFAULT 0,
                "init_violations" INTEGER NOT NULL DEFAULT 0,
                "final_violations" INTEGER NOT NULL DEFAULT 0,
                "final_dh" INTEGER NOT NULL DEFAULT 0,
                "final_obj" REAL NOT NULL DEFAULT 0.0,
                "sus_answers_json" TEXT NOT NULL,
                "sus_score" REAL NOT NULL,
                "tlx_answers_json" TEXT NOT NULL,
                "tlx_score" REAL NOT NULL,
                "notes" TEXT DEFAULT '',
                "created_by" TEXT NOT NULL DEFAULT 'system',
                "created_at" TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            '''
        )

        from app.services.portstow_service import ensure_portstow_seed
        ensure_portstow_seed(conn)
