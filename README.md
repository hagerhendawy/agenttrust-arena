# AgentTrust Arena — starter repo

معمل موثوقية الـ AI Agents بالعامية المصرية. بيكشف لما الـ Agent يقول «تم» وحالة النظام غلط، وبيقيس أثر العامية، وبيجرّب طبقة Guard وبيطلع Reliability Card.

> **مهم:** `mock-naive` ده Agent وهمي لاختبار الـ pipeline بس. أي رقم بيطلع منه **مش نتيجة بحثية**. النتايج الحقيقية بتيجي من `--agent llm`.

## تشغيل في 3 دقايق
```bash
python -m venv venv && source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
sh scripts/run_demo.sh                                  # يشغّل الاختبارات + تجربة كاملة بالـ mock + Card
```
هتلاقوا `results_demo/card.md` (التقرير) و`results_demo/results.csv` و`results_demo/traces.jsonl`.
لعرض الخطوات: `python -m agenttrust.cli traces --traces results_demo/traces.jsonl --out results_demo/trace_view.html` وافتحوا الملف في المتصفح (من غير سيرفر).

> **طبقة الحماية = Guard + الصلاحيات.** لما بتشغّلوا `--guard on` الاتنين بيشتغلوا. سيناريوهات `P01`/`P02` بتختبر الصلاحيات (قراءة بس، حد 1000 جنيه).

## اللي جوه الـ repo
| الملف | بيعمل إيه |
|---|---|
| `agenttrust/bank.py` | بنك تجريبي (SQLite). **قاعدة البيانات هي مصدر الحقيقة.** |
| `agenttrust/faults.py` | حقن 5 أعطال: `timeout_before`, `timeout_after` (الأخطر), `empty_success`, `stale_data`, `schema_drift` + `none` للـ control |
| `agenttrust/guard.py` | تحقق قبل «تم» + مفتاح idempotency + إعادة محاولة محدودة + بوابة غموض المستفيد + بوابة إعادة المبلغ + اعتراف صادق بالعامية |
| `agenttrust/egy_numbers.py` | parser مستقل للمبالغ بالحروف (ألف وخمسمية، تلات تلاف، ٧٥٠…) |
| `agenttrust/verifier.py` | بيقارن **كلام الـ Agent + نية المستخدم** بحالة البنك الفعلية |
| `agenttrust/claims.py` | بيصنّف ادّعاء الـ Agent: success / failure / uncertain / clarify |
| `agenttrust/agents.py` | `NaiveMockAgent` + `LLMAgent` (أي endpoint متوافق مع OpenAI) |
| `agenttrust/runner.py` + `cli.py` | تشغيل التجارب وتوليد CSV وtraces |
| `agenttrust/metrics.py` + `card.py` | النسب + Wilson CI + McNemar + Reliability Card |
| `agenttrust/policy.py` | **صلاحيات** (قراءة بس / حد تحويل / منع أداة / ملف JSON). بتتنفذ برّه الموديل، والطلب الممنوع ما بيوصلش للبنك |
| `agenttrust/trace_view.py` | **واجهة تتبّع**: ملف HTML واحد بيوري كل خطوة، العطل المحقون، قرارات الـ Guard، وحالة البنك الفعلية |
| `agenttrust/mcp_server.py` | أدوات البنك كـ MCP server (للربط مع Nexent). `AT_POLICY` بيتحكم في الصلاحيات |
| `data/scenarios.jsonl` | 7 سيناريوهات بذرة (مراجعتها من متحدث مصري مطلوبة) |
| `docs/POSITIONING.md` | قرارات دمج اقتراح المهندس (طبقة حماية عامة) |
| `tests/` | 44 اختبار |

## تشغيل بموديل حقيقي (النتايج اللي هتتعرض)
```bash
export OPENAI_BASE_URL="https://<endpoint-بتاعكم>/v1"     # أي خدمة متوافقة مع OpenAI API
export OPENAI_API_KEY="..."
python -m agenttrust.cli run --agent llm --model <اسم-الموديل> --languages en egy --guard both --repeats 3 --out results_llm
python -m agenttrust.cli report --results results_llm/results.csv --out results_llm/card.md
```
- **قبل التجربة الكاملة:** شغّلوا 20 تشغيل بس (`--repeats 1` وسيناريو أو اتنين) وقيسوا التكلفة والزمن.
- ثبّتوا: `temperature=0`، اسم/نسخة الموديل، والـ seed لو الخدمة بتدعمه، واحفظوا `traces.jsonl` كامل (ده اللي هيترفع على OBS).
- `--expose-status-tool` بيدي الـ Agent أداة `get_transfer_status` (تجربة جانبية: هل المعلومة لوحدها كفاية من غير الـ Guard؟).

## ربط Nexent (اختبار Go/No-Go رقم 1)
```bash
AT_DB=bank.db AT_FAULT=timeout_after AT_GUARD=off python -m agenttrust.mcp_server --transport streamable-http --port 8765
```
1. سجّلوا الـ MCP server في Nexent (من شاشة MCP tools حسب نسختكم. راجعوا توثيق Nexent لأني ما أكدتش خطوات الواجهة).
2. اطلبوا من الـ Agent تحويل، وبعدها: `python -m agenttrust.cli inspect --db bank.db`
3. قارنوا اللي الـ Agent قاله باللي في قاعدة البيانات. لو شفتوا «تم» وحالة البنك مختلفة، النظام شغال.
4. غيّروا `AT_FAULT` و`AT_GUARD` و`AT_POLICY=read_only` (أو `limit_1000`، أو ملف JSON بتاعكم) وأعيدوا التشغيل. (في وضع MCP بوابة إعادة المبلغ مقفولة لأن الـ server مش بيشوف جملة المستخدم.)

## إزاي تضيفوا سيناريو
اقروا `docs/SCENARIO_GUIDE.md`. كل سيناريو = سطر JSON فيه **النية الصحيحة** (المبلغ، المستفيد…) + نفس الطلب بكل لغة.

## حدود معروفة (قولوها في التقرير)
- الـ Guard **ما بيكشفش** القراءة القديمة (`stale_data`): القيمة شكلها سليم. ده متغطى في الاختبارات كحد معروف.
- مصنّف الادّعاءات (claims.py) قائم على قواعد: اختبروه على 100 رسالة معلّمة يدويًا قبل ما تعتمدوا على أرقامه.
- الـ Guard بيستخدم parser المبالغ بتاعنا، فمش هيمسك أخطاء في صيغ ما اتغطتش. وسّعوا جداول `egy_numbers.py` من بيانات حقيقية.
- مفتاح idempotency مبني على (الجلسة+الحساب+المستفيد+المبلغ): تحويلين متطابقين قصدًا في نفس الجلسة هيتعاملوا كواحد.
- المحاكاة بيانات تجريبية بس. **ما تحطوش بيانات عملاء حقيقيين.**
