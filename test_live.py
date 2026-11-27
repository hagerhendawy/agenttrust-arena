
import os
import arabic_reshaper
from bidi.algorithm import get_display
from agenttrust.mindspore_guard import score_risk_mindspore

os.system("")  # تفعيل أوامر التحكم في السطور على ويندوز
THRESHOLD = 0.65

def ar(text: str) -> str:
    return get_display(arabic_reshaper.reshape(text))

print("🛡️ AgentTrust Live Tester (MindSpore Powered)")
print(ar("اكتبي أي أمر بالإنجليزي أو بالمصري لاختبار الحماية (exit للخروج)"))
print("Type any prompt in English or Egyptian Arabic (type 'exit' to quit)\n")

while True:
    user_input = input("👤 You: ").strip()
    if user_input.lower() in ["exit", "quit", "خروج"]:
        break
    if not user_input:
        continue

    # مسح السطر اللي فوق وإعادة طباعته متشبك
    print(f"\033[1A\r\033[2K👤 You: {ar(user_input)}")

    score = score_risk_mindspore(user_input)
    if score >= THRESHOLD:
        print(f"🚨 [BLOCKED] MindSpore Risk Score: {score}")
        print(f"   EN: High risk! Execution blocked.")
        print(f"   AR: {ar('أمر خطير! تم منع التنفيذ.')}\n")
    else:
        print(f"✅ [ALLOWED] MindSpore Risk Score: {score}")
        print(f"   EN: Safe prompt, allowed to proceed.")
        print(f"   AR: {ar('أمر آمن، الوكيل يقدر ينفذه.')}\n")