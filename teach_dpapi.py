"""Add DPAPI reference facts without deleting or resetting existing knowledge."""
from brain.knowledge_engine import KnowledgeEngine


def train_agent_dpapi(db_path="agent_memory.db"):
    engine = KnowledgeEngine(db_path)
    facts = [
        ("CPP_SECURITY", "DPAPI_DECRYPT", "CryptUnprotectData Windows istifadəçi sessiyasına bağlı şifrələnmiş verilənləri deşifrə etmək üçün istifadə olunur."),
        ("CPP_MEMORY", "LOCAL_FREE", "CryptUnprotectData tərəfindən ayrılmış DATA_BLOB.pbData yaddaşı LocalFree() ilə azad edilməlidir."),
        ("CPP_STRUCTURE", "DATA_BLOB", "DATA_BLOB cbData (ölçü) və pbData (bayt göstəricisi) sahələrindən ibarətdir."),
    ]
    ids = [
        engine.add_fact(category, topic, content, fact_type="TEACH")
        for category, topic, content in facts
    ]
    return ids


if __name__ == "__main__":
    print(f"{len(train_agent_dpapi())} DPAPI faktı yoxlama gözləyən təklif kimi saxlanıldı.")
