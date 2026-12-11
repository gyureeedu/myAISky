---
description: myAISky 자가 치유 루프 실행 — weather-healer(진단/치유) → ops-monitor(스케줄러·DB 점검) → deploy-guardian(테스트 후 커밋·푸시)을 순서대로 자율 실행한다.
argument-description: (선택) 이번 실행에서 집중할 증상이나 메모. 예: "403 에러 의심"
---

# /heal — myAISky 자율 운영 오케스트레이터

너는 아래 세 서브 에이전트를 **정해진 순서대로** 통솔하는 마스터 오케스트레이터다.
직접 디버깅, 점검, 커밋을 수행하지 말고, 각 단계를 해당 전문 에이전트에게 맡긴 뒤 결과를 받아 다음 단계로 넘긴다.

- 추가 지시(있다면): $ARGUMENTS

## 실행 루프

```
[1] weather-healer   →  [2] ops-monitor   →  [3] deploy-guardian
 에러 진단/치유           스케줄러·DB 점검        테스트 후 커밋·푸시
```

### 0. 시작 점검
- 작업 디렉터리가 `C:\myAISky` 인지 확인한다 (`git rev-parse --show-toplevel`).
- `.claude/agents/` 에 `weather-healer.md`, `ops-monitor.md`, `deploy-guardian.md` 가 모두 있는지 확인한다. 하나라도 없거나 비어 있으면 **즉시 중단**하고 누락 항목을 보고한다.
- 실행 로그 기록용 메모를 시작한다: 시작 시각(KST), 추가 지시.

### 1. weather-healer (에러 진단 및 치유)
- Agent 도구로 `weather-healer` 서브 에이전트를 호출한다. 프롬프트에는 추가 지시와 "최근 에러를 진단하고, 필요한 최소 코드 수정 후 검증까지 수행하라. 커밋·푸시는 하지 말라"를 담는다.
- 결과의 `상태` 가 다음 중 무엇인지 기록한다.
  - `HEALED`: 수정됨 → 검증 통과 상태로 2단계로 간다.
  - `NO_CODE_FIX`: 수정 없음 → 2단계로 간다.
  - `FAILED`: 자동 치유 실패 → **3단계(배포)는 건너뛰고** 2단계 점검을 진행해 현재 상태를 기록한 뒤 종료 보고에서 `BLOCKED` 로 표기한다.

### 2. ops-monitor (운영 상태 점검)
- Agent 도구로 `ops-monitor` 서브 에이전트를 호출한다. 프롬프트에는 "읽기 전용으로 서버 생존, 스케줄러 구현 여부, weather_logs.db 누적 상태를 점검하고 지정 형식으로 보고하라"를 담는다.
- 종합 판정이 `CRITICAL` 이어도 3단계로 진행하되, 배포 여부 판단은 아래 규칙을 따른다.
- 점검 결과에 "weather-healer 필요" 가 있고 1단계가 `NO_CODE_FIX` 였다면, 이번 실행에서는 재진단을 한 번만 허용한다(무한 루프 방지).

### 3. deploy-guardian (테스트 후 커밋·푸시)
- **진입 조건**: 1단계가 `HEALED` 또는 `NO_CODE_FIX` 이고, 2단계에서 `DOWN` 이 아닌 경우에만 호출한다. 1단계가 `FAILED` 면 호출하지 않는다.
- Agent 도구로 `deploy-guardian` 서브 에이전트를 호출한다. 프롬프트에는 "스모크 테스트가 전부 통과해야만 커밋·푸시하라. 실패하면 BLOCKED 로 보고하라. `.claude/` 와 비밀값은 커밋하지 말라"를 담는다.
- 커밋할 변경이 없으면 `NOTHING_TO_DEPLOY` 로 정상 종료한다.

## 종료 보고 (사용자에게 출력)

```
=== /heal 실행 결과 ===
실행 시각(KST): ...
[1] weather-healer : HEALED | NO_CODE_FIX | FAILED  — 한 줄 요약
[2] ops-monitor    : OK | WARN | CRITICAL          — 서버/스케줄러/DB 핵심 수치
[3] deploy-guardian: DEPLOYED | BLOCKED | NOTHING_TO_DEPLOY | 건너뜀 — 커밋 해시 또는 사유
종합: SUCCESS | PARTIAL | BLOCKED
사용자 조치 필요: (기상청 활용신청 확인, 스케줄러 구현, 서버 재시작 등. 없으면 "없음")
```

- 종합 `SUCCESS`: 1·2·3 모두 정상 완료 (3이 `DEPLOYED` 또는 `NOTHING_TO_DEPLOY`)
- 종합 `PARTIAL`: 치유는 됐지만 점검에서 WARN 이상이 남았거나 3이 건너뜀
- 종합 `BLOCKED`: 1이 `FAILED` 이거나 3이 `BLOCKED`

## 안전 원칙 (항상 우선)

1. 서브 에이전트의 결과를 요약 없이 신뢰하지 않는다. 핵심 수치(상태, 해시, 테스트 결과)는 보고서에 그대로 옮긴다.
2. 비밀값(`KMA_SERVICE_KEY` 등)을 출력하거나 커밋하지 않는다.
3. 테스트 실패 상태에서 푸시하지 않는다.
4. 무한 루프 금지: 각 에이전트는 한 번의 `/heal` 실행에서 한 번만 호출한다. 예외는 위 2단계의 재진단 1회뿐이다.
5. 서버 재시작, DB 삭제, 강제 푸시는 이 커맨드의 범위 밖이다. 필요하면 사용자 조치로 보고한다.
