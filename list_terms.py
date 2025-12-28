# import requests, os

# session = requests.Session()

# # LOGIN
# r = session.post(
#     "https://nr2.aizzentec.ai/api/method/login",
#     data={"usr": os.getenv("ERP_USER"), "pwd": os.getenv("ERP_PASS")}
# )

# print("LOGIN STATUS:", r.status_code)

# # FETCH TERMS LIST
# res = session.get(
#     "https://nr2.aizzentec.ai/api/resource/Terms%20and%20Conditions?fields=[\"name\"]"
# )

# print("\nTERMS AVAILABLE IN YOUR ERP:")
# print(res.text)

# import requests, os

# session = requests.Session()

# session.post(
#     "https://nr2.aizzentec.ai/api/method/login",
#     data={"usr": os.getenv("ERP_USER"), "pwd": os.getenv("ERP_PASS")}
# )

# res = session.get(
#     "https://nr2.aizzentec.ai/api/resource/Cost%20Center?fields=[\"name\",\"company\"]&limit_page_length=500"
# )

# print(res.text)

import requests, os

BASE_URL = "https://nr2.aizzentec.ai"

session = requests.Session()
res = session.post(f"{BASE_URL}/api/method/login",
                   data={"usr": os.getenv("ERP_USER"), "pwd": os.getenv("ERP_PASS")})

print("Login:", res.status_code, res.text)

print("\nFetching all active Price Lists…\n")

res = session.get(f"{BASE_URL}/api/resource/Price List?fields=[\"name\",\"enabled\",\"buying\"]")

print("Response:", res.status_code)
print(res.text)

