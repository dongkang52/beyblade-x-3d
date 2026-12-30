# 베이블레이드 X 3D 광장 (Render 배포용)

## 3단계로 바로 외부 링크 만들기
1. GitHub에 새 레포지토리를 만들고 이 폴더 안의 파일들을 전부 업로드합니다.
2. Render (https://render.com) → **New + → Web Service** → 방금 만든 GitHub 레포 선택!
3. 아래 설정 그대로 넣고 **Create Web Service**:
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 8`

배포가 끝나면 `https://어쩌고.onrender.com` 주소가 생기고,
**피클이 없는 친구들까지 링크 하나로 접속해서 회원가입(스타팅 27종 + 500C) → 3D 광장 → 상점 워크아웃 → 3개 경기장 배틀·관전·랭킹**을 함께 즐길 수 있습니다!

※ 무료 플랜은 서버가 재시작될 때 SQLite 파일(`beyblade.db`)이 초기화될 수 있습니다. 데이터를 영구 보관하려면 Render Disk(또는 외부 DB)를 연결하면 됩니다.
