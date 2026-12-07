# Инструкция для ИИ-агента: «итоги года в универе» по Пульсу РТУ МИРЭА

Человек хочет сторис-страницу в духе Spotify Wrapped про свой учебный год: посещаемость каждой пары, оценки, пересдачи, долги. Данные берутся из Пульса (https://pulse.mirea.ru) через его внутреннее API. Нужен только Python 3.8+, без пакетов.

## Правила

- **Пароль и куку не печатать в ответах и не сохранять.** Пароль передавать только через переменную окружения процессу `wrapped.py`. Кука лежит в `cookie.txt` (права 600) и даёт доступ к аккаунту ~2 недели.
- Страница содержит оценки и пропуски. Перед публикацией в интернет явно спроси человека.
- Не выкладывай `cookie.txt`, `site/`, `login-debug.html` (они в `.gitignore`).

## Порядок

1. Спроси у человека логин SSO (почта `...@edu.mirea.ru`), пароль, род для текстов (м/ж) и нужно ли не считать какие-то дисциплины (военная кафедра и так не считается).
2. **Предупреди заранее**: сейчас придёт код (на личную почту из ЛКС или в МАКС, смотря как у человека настроен вход), его надо прислать сразу. Сессия входа SSO живёт всего несколько минут; если код пришёл поздно, скрипт сам начнёт вход заново и придёт новый код.
3. Запусти в фоне (код будет ждать в файле):

   ```bash
   PULSE_LOGIN='...' PULSE_PASSWORD='...' PULSE_CODE_FILE=code.txt PULSE_GENDER=m PULSE_NO_SERVE=1 \
     python3 wrapped.py
   ```

   Военная кафедра не учитывается по умолчанию (`--with-military`, чтобы считать). Другие предметы можно выкинуть через `--skip "Название"`.

4. Когда в выводе появится просьба ввести код («SSO отправил код…» или «Введите код, который пришёл в МАКС…»), **сразу** попроси у человека код и запиши его в `code.txt`. Предложение привязать МАКС скрипт пропускает сам.
5. После «готово: …/site/» страница собрана. Покажи её: `python3 -m http.server 8000 --directory site` → http://localhost:8000 (через `file://` не заиграет звук). Если умеешь, пройди слайды стрелкой → и сделай скриншоты на 412×900 и 480×640, проверь консоль на ошибки.
6. Повторная сборка (после пересдачи и т. п.): `python3 wrapped.py` или `python3 gen.py --cookie cookie.txt --out site`, пока кука жива.

Человек может сделать всё и сам: `python3 wrapped.py` в терминале спросит логин, пароль и код интерактивно.

## Если вход сломался

`wrapped.py` проходит SSO обычными HTTP-запросами. SSO МИРЭА — Keycloak с темой Keycloakify: HTML-форм на страницах нет, страница рисуется JS-ом из объекта `kcContext` в `<script>`. Скрипт берёт оттуда `pageId`, `url.loginAction` и `message.summary` и отправляет POST на `loginAction`:

- `pageId: "qr-login"` (логин/пароль) → `username`, `password`, `rememberMe=on`, `credentialId=`;
- страница кода → `emailCode=<код>`;
- шаг МАКС (`execution=max-account-config`) → `skip=skip`;
- `pageId: "login-max-otp.ftl"` (код в МАКС), состояние берётся из флагов `kcContext`:
  - обычное → `code=<6 цифр>`, `login=true`;
  - `deliveryPending` → подождать `deliveryPollAfterMillis` и отправить `deliveryPoll=true`;
  - `sendFailed` → `retry=true`;
  - `phoneNotRegistered` / `noPhoneNumber` / `isEnrollment` при `showSkip` → `skip=true`, `retry=`;
- в конце Keycloak отдаёт обычную HTML-форму `form_post` на `https://pulse.mirea.ru/api/mireaauth` (code, state), её отправляем как есть, Пульс ставит куку `Pulse.Auth.Cookie`.

Старт: `GET https://pulse.mirea.ru/api/auth/login?redirectUri=https%3A%2F%2Fpulse.mirea.ru%2Fservices&rememberMe=True`. Незнакомую страницу скрипт сохраняет в `login-debug.html` — смотри там `kcContext` (в нём есть персональные данные из SSO, не выкладывай).

## API Пульса (если надо чинить сборку)

gRPC-web: `POST https://pulse.mirea.ru/<service>/<method>`, заголовки `content-type: application/grpc-web+proto`, `x-grpc-web: 1`, `Cookie: Pulse.Auth.Cookie=...`. Тело: байт 0, 4 байта длины (big-endian), protobuf. Ответ в том же формате, кадр с флагом 0x80 — трейлер (ошибка, если данных нет). Схемы нет, поля разобраны вручную.

- `rtu_tc.rtu_attend.app.UserService/GetMeInfo`, пустой запрос → `1.1.1` id человека.
- `rtu_tc.student.api.StudentService/GetStudentsOfHuman`, `{1: human_id}` → `1[]` записи: `1.2` id студента, `2.2` группа, `3.2` статус («активный»).
- `rtu_tc.student.api.StudentService/GetStudentTermPlansWithDisciplines`, `{1: student_id}` → `1[]` семестры → `1` номер, `2[]` дисциплины → `1.1` id, `1.2` название; `2[]` план → `3[]` итоговые оценки (`2` текст, `3.1` балл, `4.3` тип Э/ЗАЧ/ЗД/КР, `5` дата {1 год, 2 месяц, 3 день}, `7.1` преподаватели), `4` учебный год {1 id, 2 "2025/2026"}, `5` полугодие {1 id, 2 "зимний"/"летний"}.
- `rtu_tc.attendance.api.AttendanceService/GetStudentAttendancesOfDisciplineInVisitingLog`, `{1: student_id, 2: discipline_id, 4: {1: year_id, 2: part_id}}` → `4[]` пары: `1.1` строка `"...|...|Present"` (`Absent`, `ExcusedAbsence`), `2.2.1` id пары, `2.2.2.1` начало (unix), `2.2.3.1` конец, `2.2.10.2` тип ЛК/ПР.
- `rtu_tc.student.api.StudentService/GetStudentDebtRetakes`, пустой запрос → `1[]`: `2` дисциплина, `3.1.1` начало, `3.2.1` конец, `3.3` аудитория.
- Сводка `LearnRatingScoreService/GetAttendancesAndLRSByDisciplinesIds` для точных цифр не годится: у сквозных предметов отдаёт только один семестр.

## Что на слайдах

Тексты подстраиваются под данные: тип личности по доле посещённых пар (от «Студент Шрёдингера» до «Хранитель аудитории»), слайды про долги и марафон пересдач появляются, только если они есть, учтены первокурсники (один семестр) и выпускники (8 семестров), род по `--gender`. Править тексты: `index.html`, блок между `/* слайды */` и `/* движок */`, каждый слайд — вызов `add({...})`.
