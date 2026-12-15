# Изменения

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
