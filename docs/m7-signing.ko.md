# M7 펌웨어 업데이트 패키지 서명

업데이트용 M7 바이너리와 정보 파일을 안쪽 TAR에 묶고, 그 TAR의 전체 바이트를 OpenSSL로 서명합니다. 배포용 TAR에는 안쪽 TAR와 분리 서명 파일이 들어갑니다.

```text
m7-update.tar
├── payload.tar
│   ├── m7-update.bin
│   └── information.txt
└── payload.tar.sig
```

아래 예시는 압축하지 않은 USTAR와 RSA PKCS#1 v1.5, SHA-256을 사용합니다. 수신 측에 기존 업데이트 규격이 있으면 해당 규격의 파일명, 서명 형식과 알고리즘을 확인합니다. [OpenSSL 서명·검증 문서](https://docs.openssl.org/3.5/man1/openssl-dgst/)

## 1. 입력 준비

- `M7_UPDATE_BIN`에 빌드가 완료된 업데이트용 바이너리 경로를 지정합니다.
- `INFORMATION_FILE`에 정보 텍스트의 경로를 지정합니다. 제품, 하드웨어 대상, 버전은 수신 측과 합의한 형식으로 기록합니다.
- `SIGNING_KEY`에 서명용 RSA 개인키의 PEM 경로를 지정합니다. 개인키는 승인된 서명 환경에 보관하고 Git이나 배포 패키지에 포함하지 않습니다.
- `TRUSTED_PUBLIC_KEY`는 수신 측이 별도로 확보한 검증용 RSA 공개키의 PEM 경로입니다.

## 스크립트로 서명과 검증

[m7_package.py](../tools/m7_package.py)를 열어 내려받거나, 이 저장소를 복제해 `tools/m7_package.py`를 사용합니다. Python 3.8 이상과 OpenSSL CLI가 필요합니다.

저장소 루트에서 위 입력 경로를 지정한 뒤 실행합니다. 스크립트만 복사한 경우 `tools/m7_package.py`를 저장한 경로로 바꿉니다.

```sh
set -eu
PACKAGE=./m7-update.tar
python3 tools/m7_package.py pack "$M7_UPDATE_BIN" "$INFORMATION_FILE" \
  "$SIGNING_KEY" "$PACKAGE"
python3 tools/m7_package.py verify "$PACKAGE" "$TRUSTED_PUBLIC_KEY"
```

`pack`은 TAR 안에 원래 바이너리 파일명을 유지하며, 같은 경로에 있는 출력 파일을 덮어쓰지 않습니다. `verify`가 성공하면 `Verified OK`와 바이너리 파일명을 출력합니다.

## 2. 서명과 패키징

입력 경로를 지정한 뒤 `tar`와 OpenSSL CLI가 있는 환경에서 실행합니다. 아래 파일명은 예시입니다. 수신 측이 빌드 결과물의 이름을 요구하면 그 이름을 유지합니다.

```sh
set -eu
umask 077
export COPYFILE_DISABLE=1

if [ "$M7_UPDATE_BIN" -ef "$SIGNING_KEY" ] || [ "$INFORMATION_FILE" -ef "$SIGNING_KEY" ]; then
  printf '%s\n' '서명용 개인키를 바이너리나 정보 파일로 지정할 수 없습니다.' >&2
  exit 1
fi
stage=$(mktemp -d)
cp "$M7_UPDATE_BIN" "$stage/m7-update.bin"
cp "$INFORMATION_FILE" "$stage/information.txt"
tar --format ustar -cf "$stage/payload.tar" -C "$stage" m7-update.bin information.txt

openssl dgst -sha256 -sigopt rsa_padding_mode:pkcs1 \
  -sign "$SIGNING_KEY" -out "$stage/payload.tar.sig" "$stage/payload.tar"

tar --format ustar -cf "$stage/m7-update.tar" -C "$stage" payload.tar payload.tar.sig
printf '%s\n' "$stage/m7-update.tar"
```

## 3. 배포 전 검증

수동으로 만든 패키지도 [m7_package.py](../tools/m7_package.py)로 검증합니다. `PACKAGE`에 생성된 `m7-update.tar`의 경로를 지정합니다.

```sh
set -eu
python3 tools/m7_package.py verify "$PACKAGE" "$TRUSTED_PUBLIC_KEY"
```

스크립트는 바깥 TAR의 두 파일, 안쪽 TAR의 서명, 서명된 안쪽 TAR의 항목 구성을 검사합니다. 정상 패키지는 `Verified OK`를 출력합니다. 배포 전에는 다음 경우의 업데이트가 모두 거부되는지 확인합니다.

- 바깥 TAR에 지정된 두 파일 외의 항목이 있거나, 필요한 항목이 빠지거나 중복된 경우
- 서명은 그대로 두고 안쪽 TAR에서 바이너리 또는 정보 파일을 각각 변경한 경우
- 서명 파일이 변경되거나 다른 공개키로 검증한 경우

## 4. 업데이트에 연결

수신 측은 바깥 TAR에 예상한 두 일반 파일이 각각 하나씩 있는지 확인합니다. 신뢰하는 공개키로 서명을 검증한 다음, 검증한 안쪽 TAR에서 바이너리와 정보 파일을 읽습니다. 제품·대상·버전이 현재 기기의 업데이트 정책과 일치할 때만 기존 설치 경로에 바이너리를 넘깁니다. 서명 검증이나 형식 검사에 실패하면 설치를 중단합니다.
