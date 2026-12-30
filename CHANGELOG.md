# Изменения

## 1.3.1 — 2026-12-30

Обновить нужно только Supwave — командой из [README](https://github.com/QJEqq/supwave#обновление). Ядро и
приложение те же, что в 1.1.0.

- **Ноду можно удалить вместе с каналами, даже если она уже не отвечает.** Каналы сами переедут на
  остальные ноды с теми же досками, документами и ключами — ссылки у юзеров не меняются. Другой ноды
  нет — подождут, пока её добавишь. Раньше такая нода не удалялась: сначала сними каналы, а снять их
  было нечем.
- **Канал можно перенести на другую ноду**: нажми на его ноду в «Каналах». Связь прервётся на
  несколько секунд; не встал на новой — вернётся на прежнюю.
- «Пересоздать» и смена носителей работают, и когда нода канала не отвечает: новый канал встанет на
  другую.
- Нода молчала, а потом ожила — Supwave снимет с неё каналы, которые за это время переехали. Заодно
  снимутся и те, что остались на нодах от прежних версий.

---

A node can now be removed together with its channels, even when it no longer answers: the channels move to
the other nodes with the same boards, documents and keys, so users keep their links. With no other node they
wait for a new one. A single channel can be moved too: click its node in the channel list. Re-creating a
channel now works when its node is silent, and a node that comes back is cleared of the channels that have
left it. Update only Supwave.

## 1.3.0 — 2026-12-30

Обновить нужно только Supwave — командой из [README](https://github.com/QJEqq/supwave#обновление). Ядро и
приложение те же, что в 1.1.0.

- **Значок Telegram в шапке веб-морды** ведёт в канал проекта. Вышла версия новее твоей — на нём
  загорается красная точка и горит, пока не обновишь Supwave. Приложение, ноды и панель держатся на
  одном ядре: если панель отстала, канал с новым приложением может не подняться.
- Про новую версию каждая панель узнаёт сама: раз в час спрашивает у GitHub, какой релиз Supwave
  последний. GitHub видит при этом то же, что при `git pull`, — адрес сервера. Выключить —
  `UPDATE_CHECK=off` в `.env`.
- В шапке видно, какая версия Supwave стоит.
- Справа от вкладок больше нет лишних стрелок прокрутки.

---

A Telegram icon in the header of the admin page leads to the project's channel. When a newer version of
Supwave is out, a red dot appears on it and stays until the panel is updated. Each panel asks GitHub for
the latest release once an hour; `UPDATE_CHECK=off` turns that off. The header also shows the version of
the panel. Update only Supwave.

## 1.2.0 — 2026-12-29

Обновить нужно только Supwave — командой из [README](https://github.com/QJEqq/supwave#обновление). Ядро и
приложение те же, что в 1.1.0.

- **Кончилась подписка — канал встаёт на паузу, а не удаляется.** Так же, если кончился трафик,
  юзера отключили или убрали из сквада. Из подписки и с ноды канал уходит, а доска, документ и
  ссылка остаются за ним. Продлили — ближайшая сверка вернёт тот же канал, новая ссылка телефону не
  нужна. Если вернуть прежний нельзя (Яндекс удалил доску), заведётся новый.
- Хранится канал на паузе 30 дней, срок меняется в «Настройки → Канал без подписки» (0 — снимать
  сразу). Канал юзера, удалённого из Remnawave, — не дольше суток.
- **Прежние доска и документ удаляются с аккаунта Яндекса сами** — когда канал пересоздали, сменили ему
  носители или сняли насовсем. Раньше они копились на аккаунте. Удаляются по одному в минуту с
  аккаунта, документ — в корзину Диска. Выключить — `DOC_CLEANUP=off`. То, что накопилось до
  обновления, Supwave не трогает.
- Доступ пропадает в начале сверки. Раньше она сначала заводила новые каналы, а это минуты. И если нода
  не отвечала, канал оставался в подписке, пока она не вернётся.
- Общую ссылку из `OPENFLUX_LINE` юзер с каналом на паузе больше не получает.
- В «Каналах» видно, кто на паузе, почему и когда канал удалится; кнопка «удалить» снимает его сразу.

Проверено на стенде с поддельными Remnawave, нодой и Яндексом. На живом аккаунте Яндекса удаление
досок и документов ещё не проверялось: если не выйдет, на плитке «Пул аккаунтов» будет «не
удаляются» с причиной.

---

When a subscription ends, runs out of traffic or the user is disabled, the channel is now paused, not
deleted: it leaves the subscription and the node but keeps its board, document and link, and comes back
unchanged at the next reconcile after a renewal. A paused channel is kept for 30 days (set in the
settings), then removed for good. The old board and document of a re-created or removed channel are now
deleted from the Yandex account; `DOC_CLEANUP=off` turns that off. Update only Supwave.

## 1.1.0 — 2026-12-28

**Обновляй всё вместе:** Supwave — командой из [README](https://github.com/QJEqq/supwave#обновление), ядро на ноды он
разошлёт сам, а на телефон нужна [Avaca 1.0.7](https://github.com/QJEqq/avaca/releases).

- **Новый носитель «телемост»** (по умолчанию выключен). Supwave создаёт каналу встречу
  Яндекс Телемоста на аккаунте пула, нода и телефон заходят в неё гостями, и трафик идёт внутри
  видео. Куки на ноду для этого не уходят. Приоритет 80, выше доски: пока звонок не слышно,
  канал везут остальные носители.
- Телемосту нужно ядро OpenFlux
  [`v0.17.1-avaca.2`](https://github.com/QJEqq/OpenFlux/releases/tag/v0.17.1-avaca.2)
  и на ноде, и в приложении: формат видео новый. Старая Avaca едет по остальным носителям.
- **Звонок расходует трафик и без дела: около 600 МБ в час** и на телефоне, и на ноде, почти всё —
  входящий (замер на ноутбуке). Тем, у кого мобильный интернет с лимитом, лучше дать другой носитель.
- Телемост не видит вход в аккаунт — Supwave переспрашивает Доски. Если не видят и они,
  аккаунт помечается «нет входа», и следующий канал берёт другой.
- С новым ядром канал с несколькими носителями не застревает на том, который
  пропускает только в одну сторону: данные уходят на рабочий запасной примерно за 30–40 секунд.
  Нода и приложение чинят каждый своё направление, поэтому обновлять нужно оба.
- С новым ядром новое соединение к сайту не виснет на 10 секунд, если ему достался номер
  только что закрытого: раньше так застревало примерно одно из 270 на странице из многих файлов.
  Чинит ядро ноды, его ставит сама панель.
- В окне носителей канала и в «Настройках» у каждого носителя теперь только сервис и примерная
  скорость, без подробностей проб.

Проверено на стенде с поддельным Яндексом, в настоящем звонке с ноутбука (250–350 КБ/с) и неделю
вживую, на сервере и телефоне.

---

A new carrier, off by default: Supwave makes a Yandex Telemost meeting for a channel, the node and the
phone join it as guests, and the traffic goes inside the video. It needs the core `v0.17.1-avaca.2` on
the node and Avaca 1.0.7 on the phone. A call takes about 600 MB an hour even when idle, so give
another carrier to those on a metered mobile connection. With the new core a channel with several
carriers no longer stays on one that works one way, and a new connection no longer hangs for 10 seconds
on a port just closed. Update the nodes, the app and Supwave together.

## 1.0.0 — 2026-12-15

Первый выпуск с номером: до него Supwave обновляли просто по ветке `main`.

**Обновляй всё вместе:** Supwave — командой из [README](https://github.com/QJEqq/supwave#обновление), ядро на ноды он
разошлёт сам, а на телефон нужна [Avaca 1.0.5](https://github.com/QJEqq/avaca/releases). У cups
новый формат сообщений, и ядро OpenFlux
[`v0.17.1-avaca.1`](https://github.com/QJEqq/OpenFlux/releases/tag/v0.17.1-avaca.1) нужно на обеих
сторонах.

- **Канал, который не завёлся, не пропадает из списка.** Он помечен «без носителей», «ждёт
  доску» или «не завёлся», кнопка «почему» показывает причину, а носители можно сменить тут же.
  Supwave пробует ещё раз сам: раз носители не создаются, то всё реже, через 10, 20, 40 минут и
  так до раза в 6 часов. «Сверить сейчас» пробует сразу.
- **Все носители можно выключить:** канал снимется с ноды и останется в списке.
- **Слежение за досками и аккаунтами Яндекса.** Сначала Supwave спрашивает ноду, живой ли у неё
  канал, и только если нода не знает или доска лежит — сам Яндекс. Пока все доски живы, лишних
  запросов нет.
- **Носители ползунками:** доска, волга, cups, Авито. Общий набор для новых каналов и свой у
  любого канала.
- **Новые каналы на одном Авито не заводятся:** с декабря 2026 он создаёт комнаты только своим
  сотрудникам.

Проверено на стенде (код панели настоящий, нода, Remnawave и Яндекс поддельные) и на странице в
браузере.

---

The first numbered release. A channel that fails to come up stays in the list with the reason, its
carriers can be changed right there, and Supwave tries again by itself, ever more rarely. Board
checks ask the node first and Yandex only when the node does not know. Update the nodes, the app and
Supwave together: Cups needs the core `v0.17.1-avaca.1` on the node and Avaca 1.0.5 on the phone.
