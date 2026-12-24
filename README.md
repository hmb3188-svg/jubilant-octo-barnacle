# 지금 뜨는 관심사 (외부 배포 + PWA)

1. GitHub 새 저장소에 이 폴더 내용을 그대로 올립니다.
2. Render.com에서 New Web Service -> 해당 GitHub 저장소 연결
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `gunicorn app:app`
3. 배포된 주소를 휴대폰 크롬에서 열고, 메뉴(⋮) -> "앱 설치" 또는 "홈 화면에 추가"를 누르면 독립 앱처럼 설치됩니다.
