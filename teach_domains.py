"""Seed curated domain facts as unreviewed proposals; never auto-trust them."""
from brain.knowledge_engine import KnowledgeEngine


def seed_data(db_path="agent_memory.db"):
    engine = KnowledgeEngine(db_path)
    facts = [
        ("DOMAIN_INFO", "azercell", "Azercell Telecom MMC - Azərbaycanda fəaliyyət göstərən mobil operator şirkətidir."),
        ("DOMAIN_INFO", "azercell.com", "azercell.com domen ünvanı Azercell şirkətinin rəsmi veb portalıdır."),
        ("NETWORK_INFO", "dns", "Domain Name System (DNS) domen adlarını IP ünvanlarına çevirən şəbəkə xidmətidir."),
    ]
    ids = [
        engine.add_fact(category, topic, content, fact_type="TEACH")
        for category, topic, content in facts
    ]
    return ids


if __name__ == "__main__":
    print(f"{len(seed_data())} fakt yoxlama gözləyən təklif kimi saxlanıldı.")
