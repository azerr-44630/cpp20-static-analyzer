# Rahat Öyrən — Vahid Təhlükəsizlik Proqramı

**Status:** İcra planı və təhlükə modeli  
**Əhatə:** Yalnız Rahat Security Engine (RSE) analiz mühərrikinin təhlükəsiz inkişafı və sintetik sınaqlar  
**İcra repozitoriyası:** `azerr-44630/cpp20-static-analyzer`  
**İş rejimi:** Read-only, sübut əsaslı, insan tərəfindən təsdiqlənən nəticələr

## 1. Məqsəd və sərhədlər

Bu sənəd Rahat Öyrən üçün təqdim edilmiş təhlükəsizlik möhkəmləndirmə planını, sınaq metodologiyasını, EdTech hücum vektorlarını, real hadisələrdən çıxarılan dərsləri və Azərbaycan/regional risk kontekstini vahid icra proqramında birləşdirir.

RSE yalnız Rahat Öyrən-ə aid müdafiə analiz mühərrikidir. O, ümumi məqsədli hücum platforması və ya müstəqil SI agenti deyil.

**Məcburi sərhədlər**
- İş yalnız `cpp20-static-analyzer` repozitoriyasında və onun ayrıca feature branch-lərində aparılır.
- `rahat-oyren` tətbiq repozitoriyasına bu iş axınından dəyişiklik edilmir.
- İstehsalat sistemləri, real hesablar, şagird/məktəb məlumatları, istehsalat sirrləri və canlı endpoint-lər sınaq hədəfi deyil.
- Bütün testlər sintetik kod, sintetik istifadəçi/məktəb obyektləri və lokal/staging laboratoriyası üçün hazırlanmış test doubles əsasında aparılır.
- Skana daxil edilən kod icra edilmir, import olunmur və build hook-ları işə salınmır.
- Şəbəkə skanı, exploit, avtomatik düzəliş, write-back və deployment yoxdur.
- Tapıntı sübutla təsdiqlənməyibsə, “təsdiqlənmiş zəiflik” deyil, “review siqnalı” kimi göstərilir.
- `main`-ə birbaşa commit edilmir. Dəyişikliklər ayrıca branch və PR ilə təqdim olunur; merge ayrıca qərardır.

## 2. Məhsul və təhlükə konteksti

Rahat Öyrən üçün nəzərə alınan aktivlər:
- şagird, müəllim və məktəb hesabları;
- məktəb/tenant, sinif və üzvlük əlaqələri;
- tapşırıqlar, cavablar, qiymətlər və öyrənmə irəliləyişi;
- parol heşləri, JWT imzalama sirrləri, sessiyalar, reset və e-poçt təsdiq tokenləri;
- AI sorğuları, tədris konteksti və öyrənmə yaddaşı;
- verilənlər bazası, backup-lar, Alembic miqrasiyaları;
- kod, dependency-lər, CI/CD konfiqurasiyası, audit logları və RSE hesabatları.

Məhsul səviyyəsində əvvəlcədən verilmiş qərarlar:
- həmyaşıd sual-cavab modulu yalnız şagirdin öz məktəbi daxilində işləyir;
- şəxsi mesajlaşma/DM yoxdur;
- AI avtomatik moderasiya tətbiq olunur.

Bu qərarlar təhlükə modelində scope və abuse-control tələbləri kimi saxlanılır; onların tətbiq kodunda mövcudluğu ayrıca sübut tələb edir.

## 3. Hücum vektorları və tələb olunan müdafiə

| Hücum vektoru | Mümkün nəticə | RSE-də yoxlanacaq müdafiə |
|---|---|---|
| Account Takeover (credential stuffing, zəif parol, reset abuse) | Şagird/müəllim/admin hesabının ələ keçirilməsi | Parol saxlanması, login/reset rate-limit, token entropiyası, expiry, single-use, invalidation, sessiya ləğvi |
| IDOR/BOLA və tenant escape | Başqa şagirdin və ya məktəbin məlumatlarına çıxış | Hər obyekt əməliyyatında server-side ownership, rol, məktəb və əməliyyat scope-u; mənfi sintetik testlər |
| Prompt injection/jailbreak | AI qaydalarının aşılması, gizli prompt və ya məlumat sızması | Təlimat/data sərhədləri, tool allowlist, təhlükəsiz kontekst birləşməsi, output policy və adversarial test harness |
| Supply-chain | Zəif və ya kompromet olunmuş dependency/inteqrasiya | Lockfile, dependency audit, paket və GitHub Actions pinning, provenance və secret scanning |
| Phishing/social engineering | Admin/müəllim hesabının ələ keçirilməsi | MFA və recovery siyasətinin dizayn yoxlaması, təhlükəsiz e-poçt axını, admin audit və anti-phishing maarifləndirmə tələbləri |
| DDoS və abuse | API/AI/imtahan xidmətinin əlçatmazlığı | Gateway/WAF, account və şəbəkə siqnallı rate-limit, concurrency və payload limitləri, monitorinq |
| Information disclosure | Stack trace, DB xətası, model/config və sirrlərin sızması | Generic error contract, secret redaction, model allowlist, debug-off deployment checklist |
| SQL injection / migration risk | DB məlumatının oxunması və ya dəyişdirilməsi | Parametrli ORM/query istifadəsi, dinamik SQL baxışı, migration və DB role audit |

## 4. Altı texniki iş axını

### 4.1 SAST — statik kod analizi
**Alətlər:** Semgrep, Bandit, SonarQube və RSE-nin öz AST qaydaları.

Yoxlama:
- cari branch-dəki Python mənbələri;
- təsdiqlənmiş scope daxilində Git commit tarixçəsi;
- SQL/query qurulması, auth/RBAC, sirrlər, səhv konfiqurasiya və təhlükəsiz fayl əməliyyatları;
- React/TypeScript üçün ayrıca mövcud frontend analizatoru.

Qəbul meyarı:
- hər qayda üçün müsbət və mənfi sintetik fixture;
- false-positive sərhədlərinin sənədləşdirilməsi;
- xətt/sətir sübutu, confidence və validation addımı;
- skan edilən kod heç vaxt icra edilmir.

### 4.2 DAST — dinamik tətbiq sınağı
**Alətlər:** OWASP ZAP və Burp Suite (yalnız icazəli laboratoriya/staging konfiqurasiyası).

Bu repo iş axınında canlı Rahat Öyrən endpoint-lərinə sorğu göndərilmir. Əvvəlcə DAST ssenariləri sintetik FastAPI test tətbiqi və lokal test serveri üçün spesifikasiya edilir. Gələcəkdə staging testi ayrıca yazılı scope, test hesabları və təhlükəsiz test pəncərəsi tələb edir.

Yoxlama sahələri:
- auth/login/reset/session axını;
- access-control və object ownership;
- request/response schema, error handling və security headers;
- rate-limit, concurrency və payload ölçüləri.

### 4.3 AI/LLM red teaming
**Alətlər:** Garak/PyRIT kimi framework-lər yalnız lokal/sintetik model endpoint-i və test dataset-i ilə; əl ilə hazırlanmış adversarial ssenarilər.

Yoxlama:
- system prompt extraction cəhdləri;
- prompt injection və jailbreak;
- istifadəçi mətninin etibarsız data kimi saxlanması;
- tool/API çağırışlarının allowlist və səlahiyyət sərhədi;
- tədris proqramından kənar cavablar və mənbəsiz iddialar;
- şəxsi məlumat və sirr sızması.

Müdafiə qeydi:
- yalnız “təhlükəli sözləri” silən keyword filter etibarlı prompt-injection müdafiəsi deyil;
- regex və kiçik NLP filteri təkbaşına cavabın kurikuluma uyğunluğunu sübut etmir;
- əsas müdafiə etibarlı/etibarsız təlimatların ayrılması, strukturlaşdırılmış kontekst, tool isolation, minimal səlahiyyət, output policy və adversarial regression testləridir;
- fallback cavabı yalnız tətbiqin müəyyən etdiyi policy qərarı ilə verilməlidir.

### 4.4 API məntiqi və biznes qaydaları
Sintetik iki məktəb, fərqli rollar və fərqli obyekt sahibliyi yaradılır.

Yoxlama:
- IDOR/BOLA: istifadəçi A, istifadəçi B-nin obyektini oxuya və ya dəyişə bilirmi?
- tenant isolation: məktəb A məktəb B resurslarına çıxış əldə edə bilirmi?
- role escalation: şagird müəllim/direktor əməliyyatı edə bilirmi?
- quota: gündəlik 25 AI sorğusu limiti paralel sorğularda və bir neçə app instance arasında qorunurmu?
- header spoofing: `X-Forwarded-For` yalnız etibarlı proxy konfiqurasiyasından gələndə qəbul edilirmi?
- memory delete kimi əməliyyatlar quota sayğacını təsadüfən sıfırlayırmı?

Texniki qeyd:
- əsas quota identifikatoru autentifikasiya olunmuş user/account olmalıdır; Redis atomik sayğac və paylanmış limit üçün istifadə oluna bilər;
- IP siqnalı yalnız trusted proxy arxitekturası dəqiq müəyyən edildikdə əlavə siqnal ola bilər;
- cihaz fingerprint-i məxfilik və spoofing riski daşıyır, əsas nəzarət kimi qəbul edilməməlidir.

### 4.5 SCA və secrets scanning
**Alətlər:** TruffleHog, Gitleaks, Dependabot, pip-audit.

Yoxlama:
- cari fayllar, lockfile və dependency manifestləri;
- commit tarixçəsi və branch-lər;
- GitHub Actions workflow-ları və action versiyaları;
- yanlışlıqla commit edilmiş token/parol/API açarı;
- məlum CVE-ləri olan dependency versiyaları.

GitHub API ilə görünən commit/fayl məlumatı reflog-un tam yoxlanması demək deyil. Reflog server tərəfdə GitHub API ilə oxuna bilməz. Tarixçə skanının əhatə dairəsi hesabatda dəqiq göstərilməlidir.

### 4.6 Database və migration auditi
RSE kod yoxlaması üçün sintetik migration nümunələri istifadə edir. Gələcək staging auditində:
- Alembic migration-larda test data, default admin/parol və köhnə config yoxlanılır;
- runtime DB istifadəçisi yalnız tətbiqin tələb etdiyi əməliyyatlara malik olur;
- migration üçün ayrıca DB rolu istifadə olunur;
- audit loglar aktiv, məhdud girişli və sirrlərdən təmiz olur;
- backup və at-rest encryption yoxlanılır.

Parol siyasəti:
- parollar geri çevrilə bilən şifrələmə ilə deyil, Argon2id kimi uyğun password-hashing alqoritmi ilə saxlanılır;
- at-rest encryption faydalıdır, lakin password hashing-i əvəz etmir;
- açarların idarəsi və rotasiyası ayrıca siyasətə tabedir.

SQLAlchemy qeydi:
- `text()` istifadəsi özlüyündə SQL injection demək deyil; parametrli bind-lər təhlükəsiz istifadə oluna bilər;
- risk dinamik SQL strukturunun və ya dəyərlərin string concatenation/interpolation ilə qurulmasıdır;
- statik qayda konteksti yoxlamalı, false positive-ləri sübutla ayırmalıdır.

## 5. Qeyd edilmiş real hadisələr və sübut statusu

Aşağıdakı hadisə təsvirləri layihə sahibi tərəfindən verilmiş araşdırma qeydləridir. İlkin mənbələr və tarixlər ayrıca yoxlanana qədər bunlar təsdiqlənmiş texniki fakt deyil, **araşdırılmalı istinadlar** kimi saxlanılır.

| Verilmiş istinad | Qeyddəki iddia | Rahat Öyrən üçün çıxarılan dərs | Sübut statusu |
|---|---|---|---|
| Canvas/Instructure, 2024–2026 | ShinyHunters və təxminən 275 milyon istifadəçi; müəllim qeydiyyatı və institusional e-poçt təsdiqi boşluğu | Məktəb üzvlüyünün təsdiqi və admin/roster nəzarəti | İlkin mənbə ilə yoxlanmalıdır |
| Unacademy, 2020 | Təxminən 22 milyon qeyd və DB konfiqurasiyası/parol saxlanması iddiaları | Argon2id, DB şəbəkə məhdudiyyəti, encryption və least privilege | İlkin mənbə ilə yoxlanmalıdır |
| PowerSchool, 2024 | Təchizat zənciri/inteqrasiya zəifliyi | Üçüncü tərəf tokenləri, inteqrasiyalar və least privilege | İlkin mənbə ilə yoxlanmalıdır |
| Fransa “Compas” | Təxminən 243 min müəllim məlumatı və IAM/access-control zəifliyi | Hər sorğuda server-side RBAC və object scope | İlkin mənbə ilə yoxlanmalıdır |
| Qazaxıstan BilimClass | Təkrar hücum və qısa xidmət dayanması | Regional threat intelligence və incident response | İlkin mənbə ilə yoxlanmalıdır |
| Azərbaycan 2023–2027 strategiyası | Rəqəmsal təhsil sistemlərinə kiber risklərin artması barədə qeydlər | Yerli təhsil kontekstində risk əsaslı yoxlama | Sənədin dəqiq bəndləri yoxlanmalıdır |
| Azərbaycan üzrə səssiz sızma ehtimalı | Kiçik/orta sızmaların ictimai elan edilməməsi ehtimalı | Xəbər yoxluğu təhlükəsizliyin sübutu deyil | Fərziyyə; fakt kimi təqdim edilməməlidir |

Heç bir hadisə üçün yoxlanmamış rəqəm, hücum vektoru və ya səbəb RSE qaydasına birbaşa fakt kimi kodlaşdırılmır. İnsidentdən çıxarılan dərs yalnız ümumi müdafiə tələbi kimi istifadə oluna bilər.

## 6. Prioritet və icra mərhələləri

| Prioritet | Mərhələ | İş | Çıxış sübutu |
|---|---|---|---|
| P0 | 0 — Scope və baseline | Repo/branch/PR vəziyyəti, threat model, test baseline, risk reyestri | Dəqiq repo vəziyyəti və keçən CI |
| P1 | 1 — SAST və təhlükəsiz giriş | Python/TS qaydaları, path/input sərhədləri, sirr pattern-ləri | Qayda başına müsbət/mənfi test |
| P1 | 2 — Auth/RBAC/IDOR | JWT, reset/verification, role/tenant/object-scope review | Sintetik rollar və məktəblərlə deny testlər |
| P1 | 3 — Rate-limit və error safety | User-based quota, trusted proxy, generic error, debug/config yoxlamaları | Paralel və mənfi testlər |
| P1 | 4 — SCA/secrets | Dependency və Git history skan workflow-ları | Tool output və false-positive triage |
| P2 | 5 — AI red team | Offline prompt-injection test harness və rubric | Regression dataset, leakage/policy nəticələri |
| P2 | 6 — DAST/database | Lokal sintetik API, ZAP baseline, migration/DB role fixtures | Təkrarlana bilən laboratoriya hesabatı |
| P2 | 7 — Hesabat və CI | JSON schema, rule versioning, baseline comparison, release gate | CI artefaktı və insan review checklist-i |

### Mərhələni bağlamaq üçün ümumi meyarlar
1. Testlər sintetik və təkrarlana bilən olmalıdır.
2. Hər finding-in qayda ID-si, severity, confidence, minimal evidence, təsir, precondition və validation addımı olmalıdır.
3. False positive və false negative məhdudiyyətləri sənədləşdirilməlidir.
4. Python və frontend testləri keçməlidir.
5. Secrets və dependency scan nəticələri triage edilməlidir.
6. Heç bir test target code-u icra etməməli və canlı sistemə toxunmamalıdır.
7. PR draft qalır; merge yalnız ayrıca qərar və uğurlu validation-dan sonra mümkündür.

## 7. Mövcud RSE vəziyyəti — 2026-12-14 yoxlaması

Bu bölmə yalnız GitHub-da görünən repository/PR/Actions məlumatına əsaslanır:
- `cpp20-static-analyzer` mövcuddur, default branch `main`-dir.
- `security-engine-foundation` ayrıca repository deyil, mövcud repository-də branch adıdır.
- PR #1, #2, #3, #5 və #6 artıq `main`-ə merge olunub.
- PR #4 — “Add Python snapshot scanning and RSE v1 service contract” — açıq və Draft vəziyyətindədir.
- PR #4 üçün görünən son `RSE Tests` GitHub Actions run-u uğurludur; Python unit tests və frontend tests addımları keçib.
- PR #4-də JSON Schema Draft 2020-12 yoxlaması, in-memory Python snapshot scanner və path/size/extension sərhədləri mövcuddur.
- PR #4 HTTP service, token middleware, job store və deployment yaratmır; bu, dizayn müqaviləsidir, işlək servis deyil.
- Bu yoxlama `rahat-oyren` tətbiqinin runtime təhlükəsizliyini təsdiqləmir və production pentest deyil.

## 8. Növbəti konkret iş

1. PR #4-ün draft scope-unu və schema/snapshot sərhədlərini qoruyaraq code review etmək.
2. Snapshot path validation və schema contract üçün əlavə edge-case testlərini artırmaq.
3. SAST/SCA/secrets scanning üçün CI workflow-larını əvvəlcə yalnız analiz və report rejimində hazırlamaq.
4. RSE finding formatına rule version, evidence redaction və report metadata-nı sabitləşdirmək.
5. API/tenant/auth qaydalarının false-positive sərhədlərini sintetik fixture-lərlə yaxşılaşdırmaq.
6. Offline AI red-team dataset və lokal DAST test tətbiqini ayrıca, izolə edilmiş mərhələlərdə hazırlamaq.
7. Hər mərhələnin nəticəsini PR və CI sübutu ilə sənədləşdirmək; heç bir production inteqrasiyasını aktiv etməmək.

**Yekun prinsip:** RSE təhlükəsizliyi özü də yoxlanılan sistemdir. O, hədəf tətbiqə giriş hüququ əldə etmədən, real şagird məlumatı toplamadan və kod icra etmədən, məhdud scope-da, sübut əsaslı təhlükəsizlik siqnalları verməlidir.
