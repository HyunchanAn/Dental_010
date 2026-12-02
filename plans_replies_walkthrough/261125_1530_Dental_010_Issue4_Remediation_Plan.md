# [ 261125 1530 랩탑 개발팀 ] (Dental_010#4 결손치 판정 임계값 정합화 및 중복 방어 실행 계획서)

## 1. 대상 이슈 및 위치

- 대상 이슈: [Dental_010#4](https://github.com/HyunchanAn/Dental_010/issues/4) (`[P1][정합성] verify_missing_teeth 기본 임계값(0.65 vs 1.55) 통일 및 README 보완`)
- 상위 Umbrella: [Dental_000#18](https://github.com/HyunchanAn/Dental_000/issues/18) (`Dental_000/plans_replies_walkthrough/261125_1530_Dental_Series_Remediation_Umbrella_Plan.md` Track 2)

---

## 2. 즉시 실행 가능 작업 (`[READY]`)

### 2.1 `src/detector.py:124` 동일 FDI 중복 키 덮어쓰기 방어
- 동일 FDI가 복수 탐지될 경우 `fdi_to_box` 딕셔너리가 후행 객체로 조용히 덮어쓰이는 문제를 방어(최고 신뢰도 선택 또는 리스트/인스턴스 분리 처리 및 단위 테스트 추가).

### 2.2 `README.md` 현행화
- L39-40 테스트 건수(`4 passed` -> 실제 통과 건수 `5 passed` 이상) 현행화 및 Python 배지/CI 버전 정합화.

---

## 3. `[FREEZE]` 보류 항목 (치과의사 임상 판단 필요)

| 항목 | 상태 | 동결 사유 및 치과의사(안현찬) 역할 |
| :--- | :--- | :--- |
| `src/detector.py:63,165-168,227,398` `verify_missing_teeth` 기본값(`r_gap_threshold=0.65`) vs `evaluate_missing_teeth_from_boxes`(`1.55`) 통일 기준 결정 | `[FREEZE / 임상 판단 필요]` | 두 진입점의 기본 임계값 불일치는 반드시 단일 상수로 통일해야 하나, `0.65`(민감도 우선, 교정 공간 폐쇄 구간 오탐 위험)와 `1.55`(특이도 우선, 좁은 결손 공간 미탐지 위험) 또는 중간값 중 어느 값을 임상 기본 기준으로 채택할지는 치과의사(안현찬)가 직접 판단·확정해야 함. |

---

## 4. 검증 기준

- 중복 FDI 입력 방어 및 단일 상수화된 임계값 전파 검증 (`pytest tests -v`).
- 최종 기본 임계값 수치는 치과의사 확정 직후 반영 및 테스트 고정.
---

# [ 261202 1008 안현찬 ] ([CLOSED] 작업 완료 확인 및 종결 승인)

- 본 계획서의 모든 구현·테스트·원격 CI 검증 및 관련 GitHub 이슈 종결을 확인하고 문서를 `[CLOSED]` 처리함.
