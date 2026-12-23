# EC2 한 대에 올리기 (발표용)

> 12/24 09:30 발표는 배포한 서버에 Windows PC의 브라우저로 접속해서 한다.
> 서버 한 대에 Docker Compose로 모두 올린다. ECS·RDS·Terraform은 쓰지 않는다. 파일은 [`infra/ec2/`](../infra/ec2/)에 있다.
> 명령은 2026-12-23에 Mac(Docker, arm64)에서 시험했다. 실제 EC2(x86)·실제 인증서·실제 Gmail·실제 구글 로그인은 아직 해 보지 않았다. 해당하는 곳에 `<!-- 미확인 -->`을 달았다.

| 누가 | 할 일 | 절 |
|---|---|---|
| 재호·기영 | **기영님 AWS 계정**의 콘솔에서 서버 만들기 | 1 |
| 재호 | 구글·Gmail 값 준비 | 2 |
| 조정자 | 서버 준비, 올리기, 점검 | 3~5 |
| 모두 | 발표 전 확인, 문제가 생겼을 때 | 6~9 |
| 재호·기영 | 발표가 끝난 뒤 지우기 | 10 |

**오늘 저녁까지 5절의 점검을 끝낸다.** 인증서 발급이 막히면 주소를 바꿔야 해서(8절) 당일 아침에는 늦다.

## 1. AWS 콘솔에서 만들기 (기영님 계정)

조정자에게 먼저 두 가지를 받는다: SSH **공개키 파일**과 조정자 Mac의 **공인 IP**. 저장소가 공개되어 있으므로 실제 IP나 키는 이 문서에 적지 않는다.

오른쪽 위 리전이 **아시아 태평양(서울) ap-northeast-2**인지 먼저 본다. 다른 리전에 만들면 목록에 보이지 않는다.

### 1.1 예산 알림

1. 검색창에 `Budgets` → **예산 생성** → 템플릿 **월별 비용 예산**
2. 금액 `20` USD, 알림 받을 이메일을 적고 **예산 생성**

알림은 늦게 오고(몇 시간~하루) 서버를 꺼 주지는 않는다. 돈이 나가지 않게 하는 것은 10절이다.

### 1.2 키 페어 가져오기

키는 새로 만들지 않는다. 조정자가 만든 공개키를 등록한다. 개인키는 조정자의 Mac에만 있고 누구에게도 보내지 않는다.

1. `EC2` → 왼쪽 **키 페어** → **작업** → **키 페어 가져오기**
2. 이름 `campus-ec2`, 받은 공개키 파일(`.pub`)을 올리거나 내용을 붙여 넣는다 → **키 페어 가져오기**

내용이 `ssh-`로 시작하는 한 줄이면 공개키다. `PRIVATE KEY`라고 적혀 있으면 잘못 받은 것이니 올리지 않는다.

### 1.3 서버(인스턴스) 만들기

`EC2` → **인스턴스 시작**

| 항목 | 고를 것 |
|---|---|
| 이름 | `campus` |
| 이미지(AMI) | **Ubuntu Server 24.04 LTS**, 아키텍처 **64비트(x86)** |
| 인스턴스 유형 | **t3.large**(8GB) 권장. 최소 t3.medium(4GB). 더 작은 것은 안 된다 |
| 키 페어 | 1.2에서 가져온 **`campus-ec2`** |
| 네트워크 설정 | **편집** → 퍼블릭 IP 자동 할당 **활성화** → 보안 그룹 생성, 이름 `campus-web` |
| 스토리지 | **30** GiB, **gp3** |

보안 그룹 규칙은 아래 세 개만 둔다.

| 유형 | 포트 | 소스 |
|---|---|---|
| SSH | 22 | **사용자 지정** → 조정자 Mac의 공인 IP 뒤에 `/32` ("내 IP"가 아니다) |
| HTTP | 80 | 위치 무관 `0.0.0.0/0` |
| HTTPS | 443 | 위치 무관 `0.0.0.0/0` |

- 80은 인증서를 발급받을 때 필요하다. 닫지 않는다.
- 5432·6379·8000·8001은 열지 않는다.
- "내 IP"를 고르면 콘솔을 연 컴퓨터의 IP가 들어가 조정자가 접속하지 못한다.
- 조정자의 네트워크가 바뀌면 공인 IP도 바뀐다. SSH가 응답 없이 멈추면 보안 그룹의 22번 소스를 새 IP로 고친다.
- t3.large를 고를 수 없거나 `VcpuLimitExceeded`가 나오면 새 계정의 제한이다. 무료 플랜이면 유료 플랜으로 바꾸거나, 고를 수 있는 것 중 **메모리 4GB 이상·x86**을 고른다(예: `m7i-flex.large`, 8GB). <!-- 미확인 -->

**인스턴스 시작**을 누른다.

### 1.4 탄력적 IP 붙이기

껐다 켜도 주소가 바뀌지 않게 한다. 인증서와 구글 로그인이 이 주소를 따르므로 **꼭 먼저 붙인다.**

1. `EC2` → 왼쪽 **탄력적 IP** → **탄력적 IP 주소 할당** → **할당**
2. 방금 만든 IP 선택 → **작업** → **탄력적 IP 주소 연결** → 인스턴스 `campus` → **연결**

### 1.5 조정자에게 알려 줄 것

탄력적 IP 하나면 된다. (예: `203.0.113.10`)

사이트 주소는 IP의 점을 `-`로 바꾼 것이다: `203.0.113.10` → **`203-0-113-10.sslip.io`**. 가입이나 설정이 필요 없는 공용 주소다. 아래에서는 `<주소>`로 적는다.

### 1.6 비용 (대략, 서울 리전. 콘솔에 나오는 값이 정확하다)

| 항목 | 값 | 인스턴스를 "중지"하면 |
|---|---|---|
| t3.large | 시간당 약 $0.1 (하루 약 $2.5) | 안 나간다 |
| 디스크 30GB | 한 달 약 $3 | **계속 나간다** |
| 탄력적 IP | 시간당 $0.005 (하루 약 $0.12) | **계속 나간다** |

## 2. 구글 로그인과 메일 값 준비 (재호, 선택)

안 해도 사이트는 뜬다. 구글 버튼은 "Google 로그인을 지금 쓸 수 없어요."를 보여 주고, 메일은 가지 않는다(7절). 나중에 넣을 수도 있다(2.3).

### 2.1 구글 로그인

[Google Cloud Console](https://console.cloud.google.com/) → 프로젝트 선택

1. **API 및 서비스 → OAuth 동의 화면**(Google 인증 플랫폼): 사용자 유형 **외부**
2. **대상**: "테스트" 상태 그대로 둬도 된다. [구글 안내](https://support.google.com/cloud/answer/15549945)에 따르면 이름·이메일·프로필만 요청하는 앱은 테스트 사용자로 등록하지 않아도 누구나 로그인할 수 있다. 이 앱은 그 세 가지만 요청한다. <!-- 미확인: 실제 로그인 -->
3. **클라이언트 → 클라이언트 만들기**: 유형 **웹 애플리케이션**
4. **승인된 리디렉션 URI**에 아래 한 줄을 그대로 적는다. 끝에 `/`를 붙이지 않는다.

   ```
   https://<주소>/auth/google/done
   ```

5. 클라이언트 ID와 보안 비밀번호를 2.3의 파일에 적는다.

구글 콘솔에서 고친 것은 반영되는 데 몇 분 걸릴 때가 있다. `redirect_uri_mismatch`가 나오면 4번의 글자가 다른 것이다.

### 2.2 Gmail로 메일 보내기

1. 보낼 구글 계정의 **2단계 인증**을 켠다.
2. <https://myaccount.google.com/apppasswords> 에서 앱 비밀번호를 만든다(16자). 계정 비밀번호로는 보낼 수 없다.
3. 받는 사람에게는 이 Gmail 주소가 보낸 사람으로 보인다. 개인 주소를 보이기 싫으면 새 계정을 쓴다.

### 2.3 값 파일

저장소 **밖**에 만든다. 채팅이나 문서에 붙여 넣지 않는다. 비밀값이 들어가므로 나만 읽을 수 있게 먼저 만들고 편집기로 연다.

```bash
mkdir -p ~/campus-deploy && touch ~/campus-deploy/keys.txt && chmod 600 ~/campus-deploy/keys.txt
```

```
MAIL_BACKEND=smtp
SMTP_USER=
SMTP_PASSWORD=
MAIL_FROM=
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
```

- 빈칸으로 둔 항목은 건너뛴다. 메일을 쓰지 않으면 `MAIL_BACKEND` 줄도 지운다.
- `MAIL_FROM`은 `컴원정 <주소@gmail.com>`처럼 적는다. 주소는 `SMTP_USER`와 같게 한다.
- `SMTP_HOST`(smtp.gmail.com)·`SMTP_PORT`(587)·`SMTP_USE_TLS`(1)는 Gmail 값이 기본이라 적지 않아도 된다. 465 포트는 지원하지 않는다.
- 값 뒤에 설명을 붙이지 않는다. 설명은 `#`으로 시작하는 줄에 따로 적는다.

## 3. 올릴 것 준비 (Mac, 저장소 루트)

```bash
IP=203.0.113.10                                  # 탄력적 IP
SITE="$(echo $IP | tr . -).sslip.io"
KEY=<campus-ec2 개인키 파일>; chmod 400 "$KEY"

# 운영 값 파일을 만든다. 비밀값은 새로 만들고, 화면에는 이름만 나온다.
infra/ec2/make-env.sh --from <메인 .env> --site "$SITE" --keys ~/campus-deploy/keys.txt
#   → ~/campus-deploy/.env.production   (구글·메일 값이 아직 없으면 --keys는 뺀다)
```

- `IP`·`SITE`·`KEY`는 이 터미널 창에서만 쓸 수 있다. 새 창을 열면 위의 세 줄을 다시 넣는다. 아래에서 (Mac)이라고 적은 명령은 모두 이 값을 쓴다.
- **이 파일은 한 번만 만든다.** 이미 있으면 덮어쓰지 않고 멈춘다. DB 비밀번호가 바뀌면 이미 만든 DB에 접속하지 못한다.
- **`ACME_EMAIL`을 채운다 (권장, 첫 배포 전에).** 인증서 발급이 Let's Encrypt에서 막힐 때 ZeroSSL로 저절로 넘어간다. 비워 두면 넘어가지 않아, 사람이 로그를 보고 고칠 때까지 사이트가 열리지 않는다(8절). 이 이메일은 두 발급처에 전달된다. `--keys` 파일에는 적을 수 없으니 만든 파일에서 그 줄만 고친다.

  ```bash
  sed -i '' 's/^ACME_EMAIL=.*/ACME_EMAIL=<내 이메일>/' ~/campus-deploy/.env.production
  ```

**구글·메일 값을 나중에 넣거나 바꿀 때**는 그 항목만 바꾼다. 서명 키와 DB 비밀번호는 그대로다.

```bash
infra/ec2/make-env.sh --update ~/campus-deploy/.env.production --keys ~/campus-deploy/keys.txt
scp -i "$KEY" ~/campus-deploy/.env.production ubuntu@$IP:campus/.env.production
ssh -i "$KEY" ubuntu@$IP 'chmod 600 ~/campus/.env.production && ~/campus/current/infra/ec2/dc.sh up -d'
```

서버의 `.env.production`을 직접 고쳤다면 Mac의 파일도 똑같이 고친다. 그러지 않으면 다음 `scp`가 되돌린다.

## 4. 서버 준비 (처음 한 번)

```bash
ssh -i "$KEY" ubuntu@$IP
```

서버에서:

```bash
# Docker (공식 설치 스크립트)
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu

# 스왑 2GB. 빌드하거나 사람이 몰릴 때 메모리가 모자라 죽는 것을 막는다. t3.medium이면 꼭 한다.
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab

mkdir -p ~/campus/releases ~/campus/backup
exit
```

나갔다가 다시 접속해야 `docker`를 `sudo` 없이 쓸 수 있다. `docker ps`와 `free -h`(Swap 2.0Gi)로 확인한다.

## 5. 올리기

### 5.1 코드와 값 보내기 (Mac, 저장소 루트)

```bash
SHA=$(git rev-parse --short HEAD)      # 올릴 커밋에 체크아웃해 둔다
git archive --format=tar.gz -o /tmp/campus-$SHA.tgz HEAD      # 약 20MB, 커밋된 파일만 들어간다
scp -i "$KEY" /tmp/campus-$SHA.tgz ubuntu@$IP:campus/
ssh -i "$KEY" ubuntu@$IP "cd campus && mkdir -p releases/$SHA && tar -xzf campus-$SHA.tgz -C releases/$SHA && ln -sfn releases/$SHA current && rm campus-$SHA.tgz"

# 처음 한 번만
scp -i "$KEY" ~/campus-deploy/.env.production ubuntu@$IP:campus/.env.production
scp -i "$KEY" <덤프 파일> ubuntu@$IP:campus/backup/first.dump
```

### 5.2 처음 켜기 (서버)

```bash
chmod 600 ~/campus/.env.production
cd ~/campus/current
infra/ec2/dc.sh build                                   # Mac에서는 약 2분. 서버에서는 더 걸릴 수 있다
infra/ec2/restore.sh ~/campus/backup/first.dump         # 복원 → migrate → sync_content → 검색 자료 확인 → 모두 켜기
infra/ec2/dc.sh ps                                      # migrate 말고 7개가 Up
```

`restore.sh`는 이미 자료가 있는 DB면 아무것도 바꾸지 않고 멈춘다. 끝에 `created=0 deleted=0`이 나와야 한다.

### 5.3 점검 (Mac)

```bash
infra/ec2/check.sh "$SITE"
```

10초쯤 걸린다. 모두 "정상"이어야 한다. 서버가 아니라 **밖의 컴퓨터**에서 돌려야 포트가 닫혔는지 알 수 있다.

**여기부터는 서버의 `~/campus/current`에서 한다.** Mac에서는 "값 파일을 읽을 수 없습니다"로 멈춘다.

GMS가 서버에서도 되는지 본다. GMS를 최대 5번 부르고 하루 예산에는 넣지 않는다. <!-- 미확인: EC2에서 GMS에 접속되는지 -->

```bash
infra/ec2/dc.sh exec ai-proxy python -m app.check
```

메일을 켰으면 자기 주소로 한 통 보내 본다. `SMTPAuthenticationError`가 나오면 앱 비밀번호가 틀린 것이다.

```bash
infra/ec2/dc.sh exec backend python manage.py sendtestemail <내 주소>
```

### 5.4 발표 계정 만들기 (서버)

덤프에는 샘플 연구원 10명만 있고 **이 계정들로는 로그인할 수 없다**(비밀번호가 없다). 발표 계정과 관제실용 관리자 계정을 만든다. 비밀번호는 입력받기만 하고 화면에 나오지 않는다.

**이메일은 짐작하기 어려운 것으로 한다.** `<…>` 자리에 아무 글자나 섞어 넣는다(예: `demo-` 뒤에 무작위 글자 8개). 로그인 화면을 청중이 보고, 누가 그 이메일로 비밀번호를 5번 틀리면 발표 계정이 15분 잠기기 때문이다. 실제 이메일은 이 문서에 적지 않는다.

```bash
cd ~/campus/current
# 발표 계정 (이메일 인증을 마친 상태로)
infra/ec2/dc.sh exec backend python manage.py shell -c "
import getpass
from django.utils import timezone
from apps.accounts.models import User
u = User.objects.create_user(email='<발표 계정>@example.com', password=getpass.getpass('비밀번호: '), nickname='시연연구원', email_verified_at=timezone.now())
print('만들었습니다:', u.nickname)"

# 관리자 (관제실에서 캐시 끄기·켜기)
infra/ec2/dc.sh exec backend python manage.py shell -c "
import getpass
from django.utils import timezone
from apps.accounts.models import User
u = User.objects.create_superuser(email='<관리자 계정>@example.com', password=getpass.getpass('비밀번호: '), nickname='관제담당', email_verified_at=timezone.now())
print('만들었습니다:', u.nickname, u.role)"

# 골든벨 예정 회차. 시작 시각은 발표 뒤로 둔다 (대본의 첫 장면이 이 배너다)
infra/ec2/dc.sh exec backend python manage.py shell -c "
from datetime import datetime
from zoneinfo import ZoneInfo
from apps.goldenbell.services import create_demo_event
ev = create_demo_event(title='컴원정 골든벨', scheduled_at=datetime(2026, 12, 24, 14, 0, tzinfo=ZoneInfo('Asia/Seoul')))
print(ev.id, ev.scheduled_at)"
```

- **골든벨 배너는 시작 24시간 전부터** 시작 2시간 뒤까지 나온다. 12/24 14:00 회차는 12/23 14:00부터 보인다. 그 전에 안 보이는 것은 정상이다.
- `gb_create_demo` 명령은 시작 시각을 "지금"으로 넣어, 전날 만들면 발표 때 배너가 사라진다. 쓰지 않는다.

**발표도 관리자 계정으로 하면** 조교 하루 질문 수와 전체 예산에 걸리지 않는다(1분에 10번 제한은 그대로다). 일반 계정은 하루 30번이다.

서버가 인터넷에 열려 있으므로 비밀번호는 다른 곳에서 쓰지 않는 긴 것으로 한다. 과제·복습 미리 만들기는 [`demo-scenario.md`](demo-scenario.md) 2.5절의 코드를 위처럼 `dc.sh exec backend python manage.py shell -c "…"`에 넣어 쓴다.

## 6. 발표 전 확인 (Windows PC의 브라우저)

- [ ] `https://<주소>`가 자물쇠와 함께 열린다. **발표장과 같은 네트워크에서** 본다. 학교·회사 네트워크가 `duckdns.org`나 `sslip.io`를 막으면 휴대폰 핫스팟으로 접속한다.
- [ ] **주소를 알리기 전에** 발표 PC에서 발표 계정으로 로그인해 둔다 → 새로고침해도 로그인이 유지된다. 로그인하는 장면을 보여 줄 거면 발표 PC만 휴대폰 핫스팟에 연결한다.
- [ ] 지도 3D가 뜬다. 첫 화면은 모델을 받느라 느리니 발표 전에 한 번 열어 둔다. 안 뜨면 브라우저 설정의 "하드웨어 가속"을 켠다. 그래도 안 되면 2D 목록으로 진행한다.
- [ ] 조교에게 질문 하나: 글자가 조금씩 나오고 "목업 모드" 배지가 없다.
- [ ] 관제실에서 AI 모드와 남은 예산을 본다.
- [ ] 구글 로그인·가입 메일을 보여 줄 거라면 한 번씩 해 본다. 첫 메일은 스팸함도 본다.

### 6.1 같은 와이파이는 한 사람으로 센다

요청 제한이 공인 IP 기준이다. 발표장에서 여러 명이 함께 쓰면 아래 수를 나눠 쓰고, 넘으면 "잠시 후 다시" 안내가 나온다. 1분 뒤 풀린다. 청중이 로그인 한도를 다 쓰면 **발표자도 로그인할 수 없다.**

| 1분 한도 (IP마다) | 횟수 | `.env.production`으로 바꾸기 |
|---|---|---|
| 로그인 | 30 | 안 됨 |
| 가입 | 20 | 안 됨 |
| 구글 로그인 | 20 | 안 됨 |
| 인증 메일 다시 보내기, 비밀번호 재설정 | 각각 5 | 안 됨 |
| 비로그인 추천 | 30 | 안 됨 |
| 골든벨 게스트 입장 | 200 | `GUEST_RATE_LIMIT_PER_MIN` |
| 비로그인 퀴즈, 도서관 검색 | 각각 120 | `QUIZ_ANON_RATE_LIMIT_PER_MIN`, `LIBRARY_SEARCH_RATE_LIMIT_PER_MIN` |

**한꺼번에 로그인하거나 가입하면 10초쯤 걸릴 수 있다.** 서버가 죽지 않게 4명씩 처리한다. 실패한 것이 아니니 기다린다.

**발표 계정이 잠겼을 때**("로그인 시도가 많아 잠시 잠겼어요", 맞는 비밀번호도 안 됨)는 15분을 기다리거나 서버에서 푼다.

```bash
cd ~/campus/current
infra/ec2/dc.sh exec backend python manage.py shell -c "
from apps.accounts.services import _auth_fail_key
from apps.common.redis import get_redis
print(get_redis().delete(_auth_fail_key('<발표 계정>@example.com')), '개 풀림')"
```

### 6.2 AI 예산은 모두가 나눠 쓴다

하루 50만 토큰, 조교 질문 약 230번 분량이고 자정(KST)에 0부터 다시 센다. 한 사람이 하루 30번까지 물을 수 있어서 **손님 8명이면 바닥난다.** 관리자 계정은 예산이 바닥나도 조교를 쓸 수 있지만, 일반 계정으로 발표하면 쓰지 못한다. 둘 중 하나를 한다.

- **조교 시연이 끝난 뒤에 주소를 공개한다.** (권장)
- GMS 사용량에 여유가 있으면 당일만 100만으로 올린다. 이미 쓴 양은 그대로 센다. 약 30초 걸리고 그동안 답하던 조교 글은 끊기므로 발표 전에 한다. 끝나면 `500000`으로 되돌린다.

  ```bash
  cd ~/campus/current
  sed -i 's/^AI_DAILY_BUDGET_TOKENS=.*/AI_DAILY_BUDGET_TOKENS=1000000/' ~/campus/.env.production && infra/ec2/dc.sh up -d
  ```

## 7. 메일을 켜지 않았을 때

가입은 되지만 메일은 **가지 않는다.** 그런데 화면에는 "인증 메일을 …로 보냈어요. 24시간 안에 링크를 눌러 주세요"가 그대로 나온다. 비밀번호 재설정도 같다.

인증하지 않은 계정은 로그인과 실험은 되지만 조교("이메일 인증이 필요해요")·지도교수·라운지 글쓰기를 못 쓴다. 손님 계정을 직접 인증 처리하려면 서버에서:

```bash
cd ~/campus/current
infra/ec2/dc.sh exec backend python manage.py shell -c "
from django.utils import timezone
from apps.accounts.models import User
print(User.objects.filter(email='<주소>', email_verified_at=None).update(email_verified_at=timezone.now()), '명')"
```

구글로 로그인한 계정은 인증된 것으로 처리된다.

## 8. 인증서가 발급되지 않을 때

`check.sh`가 "인증서를 믿을 수 없습니다"나 "접속하지 못했습니다"에서 멈추면 서버에서 로그부터 본다.

```bash
cd ~/campus/current
infra/ec2/dc.sh logs --tail 100 web | grep -iE "error|obtain|rateLimited"
```

| 로그 | 원인 | 할 일 |
|---|---|---|
| `timeout`, `connection refused` | 80·443이 막혔거나 IP가 다름 | 보안 그룹, 탄력적 IP가 연결됐는지, `SITE_ADDRESS` 글자를 본다 |
| `rateLimited`, `429`, `too many certificates` | 발급 한도. `sslip.io`는 공용 접미사 목록에 없어 **전 세계 사용자가 도메인 하나의 한도를 나눠 쓴다** | 아래 1 → 2 순서 |

기다리면 될 수도 있다. Caddy는 스스로 다시 시도한다. **web을 자꾸 다시 켜거나 볼륨을 지우지 않는다.** 시도할 때마다 한도를 더 쓴다.

**1. 다른 발급처로 넘어가기 (1분).** `ACME_EMAIL`을 비워 둔 채 올렸다면 지금 넣는다. Caddy가 Let's Encrypt에 실패했을 때 ZeroSSL로 넘어간다. 이미 채웠는데도 막혔으면 2로 간다. 설정에 두 발급처가 들어가는 것까지 확인했다. <!-- 미확인: 실제 발급 -->

```bash
sed -i 's/^ACME_EMAIL=.*/ACME_EMAIL=<내 이메일>/' ~/campus/.env.production
infra/ec2/dc.sh up -d && infra/ec2/dc.sh logs -f web
```

**2. 주소 바꾸기 (10분).** `duckdns.org`는 공용 접미사 목록에 있어 한도를 다른 사람과 나누지 않는다. 2026-12-23에 이 방법으로 `comwonjeong.duckdns.org`로 바꿨고, 인증서가 바로 발급됐다.

1. <https://www.duckdns.org> 에 로그인 → 이름을 하나 만들고 `current ip`에 탄력적 IP를 적는다.
2. Mac에서 `nslookup <이름>.duckdns.org`가 그 IP를 답하는지 본다.
3. 서버에서 주소를 바꾼다. 허용 호스트, 쿠키, 메일 링크, 구글 리디렉션이 모두 따라 바뀐다.

   ```bash
   sed -i 's/^SITE_ADDRESS=.*/SITE_ADDRESS=<이름>.duckdns.org/' ~/campus/.env.production
   infra/ec2/dc.sh up -d
   ```

4. 구글 콘솔에 새 리디렉션 URI `https://<이름>.duckdns.org/auth/google/done`을 더한다.
5. `check.sh <이름>.duckdns.org`로 점검한다. 옛 주소로는 더 이상 접속되지 않는다.

**인증서는 `campus-prod_caddy_data` 볼륨에 있다. 지우지 않는다.** 지우면 새로 발급받아야 하고 한도에 다시 걸릴 수 있다.

## 9. 운영

서버의 `~/campus/current`에서 실행한다.

| 할 일 | 명령 |
|---|---|
| 상태 | `infra/ec2/dc.sh ps` |
| 로그 | `infra/ec2/dc.sh logs -f --tail 100 backend` (`web`, `ai-proxy`, `celery-worker`, …) |
| 메모리 | `docker stats --no-stream` (평소 합계 약 0.5~0.7GB) |
| 하나만 다시 켜기 | `infra/ec2/dc.sh restart backend` |
| 모두 멈추기 / 켜기 | `infra/ec2/dc.sh stop` / `infra/ec2/dc.sh up -d` |
| 백업 | `infra/ec2/dc.sh exec -T postgres pg_dump -U app -Fc campus > ~/campus/backup/$(date +%m%d-%H%M).dump` |

- 서버를 재부팅하면 저절로 다시 켜진다. **`dc.sh stop`으로 멈춘 것은 재부팅해도 켜지지 않는다.** `up -d`를 한다.
- 로그는 컨테이너마다 30MB까지만 남는다.
- `POSTGRES_PASSWORD`는 바꾸지 않는다. DB는 처음 만들 때의 비밀번호를 계속 쓴다.

### 9.1 새 코드 올리기

먼저 위의 백업을 한다. 그다음 5.1의 앞 네 줄(코드 보내기)을 하고 서버에서:

```bash
cd ~/campus/current && infra/ec2/dc.sh up -d --build
```

- 마이그레이션은 저절로 돈다. 바뀌는 몇 초 동안 API 요청은 기다렸다가 처리되지만, 답하던 조교 글은 끊긴다. 발표 직전에는 올리지 않는다.
- `content/`(실험 설명)가 바뀌었으면 이어서 `restore.sh`가 하던 확인을 손으로 한다. `created`가 0이 아니면 `--dry-run`을 빼고 한 번 더 돌린다(GMS 임베딩 사용).

  ```bash
  infra/ec2/dc.sh run --rm migrate python manage.py sync_content
  infra/ec2/dc.sh run --rm migrate python manage.py embed_content --dry-run
  ```

- 여러 번 올려 디스크가 차면(`df -h /`) `docker image prune`과 `docker builder prune`을 한다. 볼륨을 지우는 `docker volume prune`과 `docker system prune --volumes`는 쓰지 않는다.

### 9.2 되돌리기

이전 폴더가 `~/campus/releases/`에 남아 있다.

```bash
cd ~/campus && ls -t releases
ln -sfn releases/<이전 SHA> current && cd ~/campus/current && infra/ec2/dc.sh up -d --build
```

코드만 돌아간다. 새 버전의 마이그레이션이 DB를 바꿨다면 이전 코드와 맞지 않을 수 있다. 그때는 백업으로 DB까지 되돌린다. **지금 DB는 사라지므로 재호님이 확인한 뒤에 한다.**

```bash
infra/ec2/dc.sh stop
infra/ec2/dc.sh rm -f postgres
docker volume rm campus-prod_postgres_data          # DB만 지운다. caddy_data는 건드리지 않는다
infra/ec2/restore.sh ~/campus/backup/<파일>.dump
```

### 9.3 AI가 안 될 때 mock으로 바꾸기

```bash
sed -i 's/^LLM_MODE=.*/LLM_MODE=mock/' ~/campus/.env.production && infra/ec2/dc.sh up -d
```

약 20초 걸린다. 돌아올 때는 `live`로 바꿔 같은 명령을 쓴다. **mock인 동안 `embed_content`나 관리자 화면의 "콘텐츠 동기화"를 돌리지 않는다.** live 검색 자료가 지워진다.

## 10. 발표가 끝난 뒤 지우기 (기영님 계정)

남길 자료가 있으면 먼저 백업(9절)을 Mac으로 받는다: `scp -i "$KEY" ubuntu@$IP:campus/backup/<파일>.dump ~/campus-deploy/`

**"중지"는 지운 것이 아니다.** 디스크와 탄력적 IP 요금이 계속 나간다. 리전이 서울인지 보고 순서대로 한다.

1. **인스턴스**: EC2 → 인스턴스 → `campus` → 인스턴스 상태 → **인스턴스 종료(삭제)**. 되돌릴 수 없다.
2. **디스크**: EC2 → 볼륨. 인스턴스와 함께 지워진다. 남아 있으면 **볼륨 삭제**. 스냅샷을 만들었다면 그것도 지운다.
3. **탄력적 IP**: EC2 → 탄력적 IP → 작업 → **탄력적 IP 주소 릴리스**. 인스턴스를 지워도 저절로 없어지지 않는다.
4. 보안 그룹 `campus-web`과 키 페어 `campus-ec2`는 돈이 나가지 않는다. 지워도 된다.
5. **구글**: OAuth 클라이언트를 지우고, Gmail 앱 비밀번호를 취소한다.
6. 조정자 Mac의 `~/campus-deploy/`(운영 비밀값, `keys.txt`)와 `campus-ec2` 개인키를 지운다.
7. 다음 날 **Billing → 청구서**에서 EC2 금액이 더 늘지 않는지 본다.
