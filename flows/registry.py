from .catalog.architecture import kien_truc
from .catalog.fraud_case import ca_an_giang
from .catalog.investigation import agent_loop
from .catalog.lifecycle import vong_doi
from .catalog.realtime import realtime
from .catalog.queue import hang_doi
from .catalog.wallet import app_khach
from .catalog.simulation import mo_phong
from .catalog.infrastructure import ha_tang
from .backend_agent import backend_agent_pipeline
from .batch_ai import batch_ai_pipeline
from .realtime_ai import realtime_ai_pipeline
from .catalog.core import chat_chong_lua, chuyen_tien_an_toan, kho_chi_bao, phat_hien, phien_dieu_tra, van_hanh, xac_minh

BUILDERS = (
    kien_truc,
    ca_an_giang,
    agent_loop,
    vong_doi,
    realtime,
    hang_doi,
    backend_agent_pipeline,
    batch_ai_pipeline,
    app_khach,
    mo_phong,
    ha_tang,
    realtime_ai_pipeline,
    phat_hien,
    phien_dieu_tra,
    chuyen_tien_an_toan,
    xac_minh,
    kho_chi_bao,
    chat_chong_lua,
    van_hanh,
)
