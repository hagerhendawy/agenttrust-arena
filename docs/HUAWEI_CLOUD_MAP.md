# خريطة Huawei Cloud (استخدموا بس اللي بتحتاجوه فعلًا)

| الخدمة | دورها | اللي لازم يتغير في الكود |
|---|---|---|
| ECS | تشغيل الـ MCP server والداشبورد والـ API والمحاكاة (Docker) وصفحة الـ Demo | لا شيء. شغّلوا `python -m agenttrust.mcp_server ...` |
| RDS | قاعدة البنك التجريبية (مصدر الحقيقة) + تخزين النتايج | `bank.py` بيستخدم SQLite دلوقتي. للانتقال لـ RDS (MySQL/PostgreSQL) استبدلوا الاتصال والـ SQL placeholders. **اتأكدوا إن الـ Verifier بيقرا من نفس القاعدة** |
| DCS for Redis | مفاتيح idempotency للـ Guard | حطوا `REDIS_URL=redis://...` وهيشتغل `RedisStore` تلقائيًا (متجرّب بـ fakeredis بس، جرّبوه على DCS الحقيقي) |
| OBS | تخزين `traces.jsonl` والنتايج عشان التحليل يتعاد من غير إعادة تشغيل الموديلات | سكريبت رفع بسيط (SDK بتاع OBS) بعد كل `run` |
| MindSpore (اختياري) | نسخة Monitor صغيرة تتقارن بالـ baseline بصدق | `docs` — مش في الـ MVP |

- أسماء الخدمات وتوفرها وحصص vouchers لازم تتأكد من منسق ICT Academy ومن حسابكم.
- سجّلوا كل ده في `docs/AI_TOOLS_LOG.md`.
