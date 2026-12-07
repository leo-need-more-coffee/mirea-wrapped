import { useEffect, useMemo, useRef, useState } from 'react'
import { SITE_URL, SITE_LABEL } from './config'

const pct = (a, b) => b ? Math.round(a / b * 100) : 0
const plural = (n, one, few, many) => { const x = Math.abs(n) % 100; const y = x % 10; return x > 10 && x < 20 ? many : y === 1 ? one : y > 1 && y < 5 ? few : many }
const short = (name = '') => name.length > 40 ? `${name.slice(0, 37)}…` : name

function persona(value, female) {
  if (value < 15) return [`Студент${female ? 'ка' : ''} Шрёдингера`, 'Пока не откроешь ведомость, непонятно: учишься ты или нет.']
  if (value < 40) return [`Свободн${female ? 'ая' : 'ый'} слушатель`, 'Ходишь, когда интересно. Остальное время у тебя свои курсы.']
  if (value < 70) return [`Стабильн${female ? 'ая середнячка' : 'ый середняк'}`, 'Не пропадаешь, но и не живёшь в аудитории. Золотая середина.']
  if (value < 90) return [`Почти отлични${female ? 'ца' : 'к'}`, 'Преподаватели знают тебя в лицо, и, кажется, это взаимно.']
  return [`Хранител${female ? 'ьница' : 'ь'} аудитории`, 'Ты ходишь на пары чаще, чем некоторые преподаватели.']
}

function Bars({ rows }) {
  const max = Math.max(...rows.map((r) => r[1] + r[2]), 1)
  return <div className="chart">{rows.map(([label, yes, no]) => <div className="chart-row" key={label}><span>{label}</span><div><i style={{ width: `${yes / max * 100}%` }} /><b style={{ width: `${no / max * 100}%` }} /></div><strong>{yes}</strong></div>)}</div>
}

function SubjectList({ rows }) {
  return <div className="subject-list">{rows.slice(0, 4).map(([name, , present, total], index) => <div key={name}><strong>{index + 1}</strong><span><b>{short(name)}</b><i><em style={{ width: `${pct(present, total)}%` }} /></i></span><small>{pct(present, total)}%</small></div>)}</div>
}

function makeSlides(data) {
  const y = data.year_att || { total: 0, present: 0 }
  const value = pct(y.present, y.total)
  const female = data.gender === 'f'
  const [type, typeText] = persona(value, female)
  const came = female ? 'пришла' : 'пришёл'
  const held = female ? 'провела' : 'провёл'
  const gradeRows = (data.results || []).filter((r) => r.grade).slice(-5).reverse()
  const slides = [
    { theme: 'lime', kicker: 'ПУЛЬС РТУ МИРЭА ПРЕДСТАВЛЯЕТ', body: <><h1>ТВОЙ<br /><em>{data.year}</em><br />В УНИВЕРЕ</h1><p>Мы посчитали каждую пару. Каждую.</p>{data.group && <span className="sticker">{data.group}</span>}</> },
    { theme: 'black', kicker: 'ГЛАВА 1 · ПОСЕЩАЕМОСТЬ', body: <><h2>В расписании стояло</h2><div className="mega">{y.total}</div><h2>{plural(y.total, 'пара', 'пары', 'пар')}</h2><p>Ты {came} на <mark>{y.present}</mark>. Это {value}%.</p></> },
    { theme: value >= 60 ? 'mint' : 'red', kicker: 'ТВОЙ ПРОЦЕНТ', body: <><div className="ring" style={{ '--p': `${value * 3.6}deg` }}><b>{value}%</b></div><h2>{value >= 80 ? 'Очень уверенно' : value >= 50 ? 'Золотая середина' : 'Было пространство для манёвра'}</h2><p>{data.hours_present} {plural(data.hours_present, 'час', 'часа', 'часов')} ты {held} на парах.</p></> },
  ]
  if (data.wdays?.length) slides.push({ theme: 'blue', kicker: 'НЕДЕЛЯ В РАЗРЕЗЕ', body: <><h2>Твои учебные дни</h2><Bars rows={data.wdays} /><p className="muted">Лайм — посещено, розовый — пропущено.</p></> })
  if (data.subjects?.length) slides.push({ theme: 'cream', kicker: 'ТОП ДИСЦИПЛИН', body: <><h2>Где тебя видели чаще всего</h2><SubjectList rows={data.subjects} /></> })
  const months = ['янв', 'фев', 'мар', 'апр', 'май', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек']
  const monthRows = (data.months || []).map(([yes, no], i) => [months[i], yes, no]).filter((r) => r[1] + r[2] > 0)
  if (monthRows.length) slides.push({ theme: 'mint', kicker: 'ГОД ПО МЕСЯЦАМ', body: <><h2>Твой учебный ритм</h2><Bars rows={monthRows} /><p className="muted">Цветной столбец — посещено, розовый — остальные отметки в журнале. Справа — число посещений.</p></> })
  if (data.spring?.total && data.autumn?.total) {
    const sp = pct(data.spring.present, data.spring.total), au = pct(data.autumn.present, data.autumn.total)
    slides.push({ theme: 'orange', kicker: 'ВЕСНА ПРОТИВ ОСЕНИ', body: <><h2>Как менялся темп</h2><div className="final-grid"><div><b>{sp}%</b><span>весна · {data.spring.present} из {data.spring.total}</span></div><div><b>{au}%</b><span>осень · {data.autumn.present} из {data.autumn.total}</span></div></div><p>{au === sp ? 'Посещаемость осталась на том же уровне.' : `Осенью ${au > sp ? 'на' : 'на'} ${Math.abs(au - sp)} п. п. ${au > sp ? 'выше' : 'ниже'}, чем весной.`}</p></> })
  }
  const slots = (data.slots || []).filter((r) => r[1] + r[2] > 0)
  if (slots.length) {
    const best = [...slots].sort((a, b) => pct(b[1], b[1] + b[2]) - pct(a[1], a[1] + a[2]) || b[1] - a[1])[0]
    slides.push({ theme: 'blue', kicker: 'ВРЕМЯ ИМЕЕТ ЗНАЧЕНИЕ', body: <><h2>Твоё время — {best[0]}</h2><Bars rows={slots.slice(0, 8)} /><p>В это время посещено {best[1]} из {best[1] + best[2]} пар — {pct(best[1], best[1] + best[2])}%.</p></> })
  }
  if (data.study_days) slides.push({ theme: 'violet', kicker: 'ДНИ В УНИВЕРЕ', body: <><h2>Дни, которые сложились</h2><div className="final-grid"><div><b>{data.present_days || 0}</b><span>дней хотя бы с одной посещённой парой</span></div><div><b>{data.full_days || 0}</b><span>дней без пропущенных пар</span></div></div><p>Всего в журналах — {data.study_days} учебных дней. Полностью посещено {pct(data.full_days, data.study_days)}% из них.</p></> })
  if (data.first) slides.push({ theme: 'cream', kicker: 'С ЧЕГО ВСЁ НАЧАЛОСЬ', body: <><h2>Первая посещённая пара</h2><div className="big-detail">{data.first.at}</div><p>{data.first.name}</p>{data.first.type && <p className="muted">Тип занятия: {data.first.type}</p>}</> })
  if (data.absent_run || data.gap_study) slides.push({ theme: 'black', kicker: 'ПАУЗЫ В РАСПИСАНИИ', body: <><h2>Когда тебя не было</h2><div className="final-grid"><div><b>{data.absent_run || 0}</b><span>пар подряд без отметки о посещении</span></div><div><b>{data.gap_study || 0}</b><span>учебных дней подряд без посещений</span></div></div><p className="muted">Каникулы и выходные не увеличивают серию учебных дней. Уважительные пропуски тоже входят в эти показатели.</p></> })
  if (data.types?.lk?.[1] || data.types?.pr?.[1]) slides.push({ theme: 'pink', kicker: 'ТЕОРИЯ И ПРАКТИКА', body: <><h2>Лекции или практика?</h2><div className="final-grid">{[['Лекции', data.types.lk], ['Практики', data.types.pr]].filter(([, r]) => r?.[1]).map(([label, r]) => <div key={label}><b>{pct(r[0], r[1])}%</b><span>{label} · {r[0]} из {r[1]}</span></div>)}</div><p>Посещаемость по типам занятий из журналов Пульса.</p></> })
  if (data.subjects_all?.length) slides.push({ theme: 'cream', kicker: 'ЗА ВСЁ ВРЕМЯ ОБУЧЕНИЯ', body: <><h2>Предметы, с которыми вы надолго</h2><SubjectList rows={data.subjects_all} /><p className="muted">Рейтинг по доле посещённых пар, а при равенстве — по их числу.</p></> })
  if (gradeRows.length) slides.push({ theme: 'violet', kicker: 'ГЛАВА 2 · СЕССИЯ', body: <><h2>Последние результаты</h2><div className="grades">{gradeRows.map((r) => <div key={`${r.name}-${r.date}`}><span>{short(r.name)}</span><b>{r.grade}</b></div>)}</div><p>{(data.debts || []).length ? `Открытых долгов: ${data.debts.length}.` : 'В данных Пульса открытых долгов нет.'}</p></> })
  const yearResults = data.results || []
  const closedResults = yearResults.filter((r) => r.score)
  if (yearResults.length) slides.push({ theme: 'mint', kicker: 'СЕССИЯ В ЦИФРАХ', body: <><h2>Что удалось закрыть</h2><div className="final-grid"><div><b>{closedResults.length}</b><span>успешных результатов за год</span></div><div><b>{closedResults.filter((r) => r.late).length}</b><span>закрыто после срока сессии</span></div><div><b>{(data.debts || []).length}</b><span>текущих долгов за всё время</span></div><div><b>{(data.retakes || []).length}</b><span>записей о пересдачах</span></div></div><p className="muted">Считаем записи результатов, включая экзамены, зачёты и курсовые.</p></> })
  for (const [label, rows] of [['Текущие долги', data.debts || []], ['Расписание пересдач', data.retakes || []]]) {
    if (rows.length) slides.push({ theme: 'violet', kicker: 'ЕСТЬ ЕЩЁ ДЕЛА', body: <><h2>{label}</h2><div className="grades">{rows.slice(0, 5).map((r, i) => <div key={i}><span>{short(r.name)}</span><b>{r.at || r.grade}{r.room ? ` · ${r.room}` : ''}</b></div>)}</div>{rows.length > 5 && <p className="muted">И ещё {rows.length - 5} в Пульсе.</p>}</> })
  }
  slides.push(
    { theme: 'orange', kicker: 'ТВОЙ СТУДЕНЧЕСКИЙ ТИП', body: <><div className="emoji">{value >= 90 ? '🗝️' : value >= 70 ? '⚡' : value >= 40 ? '🧭' : '🫥'}</div><h1 className="persona">{type}</h1><p>{typeText}</p></> },
    { theme: 'acid', kicker: `${data.year} · ФИНАЛ`, body: <><h2>Коротко о главном</h2><div className="final-grid"><div><b>{y.present}</b><span>пар посещено</span></div><div><b>{data.present_days || 0}</b><span>дней в универе</span></div><div><b>{data.full_days || 0}</b><span>идеальных дней</span></div><div><b>{pct(data.all_time?.present, data.all_time?.total)}%</b><span>за всё время</span></div></div><p>Это был твой год. Сохрани карточку — пригодится для легенды.</p></> },
  )
  return slides
}

function renderCard(data) {
  const canvas = document.createElement('canvas'); canvas.width = 1080; canvas.height = 1350
  const ctx = canvas.getContext('2d'); const y = data.year_att; const value = pct(y.present, y.total)
  ctx.fillStyle = '#c8ff47'; ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.fillStyle = '#090a0c'; ctx.font = '700 34px Manrope'; ctx.fillText('МИРЭА WRAPPED', 72, 92)
  ctx.font = '900 164px Unbounded'; ctx.fillText(String(data.year), 64, 310)
  ctx.font = '900 108px Unbounded'; ctx.fillText(`${value}%`, 64, 565)
  ctx.font = '700 38px Manrope'; ctx.fillText('посещаемость', 72, 620)
  ctx.fillStyle = '#090a0c'; ctx.fillRect(64, 720, 952, 410)
  ctx.fillStyle = '#f7f6ef'; ctx.font = '900 74px Unbounded'; ctx.fillText(String(y.present), 110, 855); ctx.fillText(String(data.present_days || 0), 580, 855)
  ctx.font = '600 28px Manrope'; ctx.fillText('пар посещено', 110, 910); ctx.fillText('дней в универе', 580, 910)
  ctx.fillStyle = '#ff55d8'; ctx.font = '800 42px Manrope'; ctx.fillText(data.group || 'РТУ МИРЭА', 110, 1045)
  ctx.fillStyle = '#090a0c'; ctx.font = '600 28px Manrope'; ctx.fillText('неофициальные итоги по данным Пульса', 72, 1245)
  ctx.font = '800 28px Manrope'; ctx.textAlign = 'right'; ctx.fillText(SITE_LABEL, 1008, 1292)
  ctx.textAlign = 'left'
  return new Promise((resolve) => canvas.toBlob(resolve, 'image/png'))
}

async function saveCard(data) {
  const blob = await renderCard(data)
  const link = document.createElement('a'); link.download = `mirea-wrapped-${data.year}.png`; link.href = URL.createObjectURL(blob); link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}

async function shareCard(data, notify) {
  const url = SITE_URL
  const text = `Мои итоги ${data.year} в РТУ МИРЭА — ${pct(data.year_att.present, data.year_att.total)}% посещаемости.`
  try {
    const blob = await renderCard(data)
    const file = new File([blob], `mirea-wrapped-${data.year}.png`, { type: 'image/png' })
    if (navigator.share && navigator.canShare?.({ files: [file] })) {
      await navigator.share({ title: 'МИРЭА Wrapped', text, url, files: [file] }); return
    }
    if (navigator.share) { await navigator.share({ title: 'МИРЭА Wrapped', text, url }); return }
    await navigator.clipboard.writeText(`${text} ${url}`); notify('Ссылка скопирована')
  } catch (error) {
    if (error?.name !== 'AbortError') {
      await navigator.clipboard.writeText(url).catch(() => null); notify('Ссылка скопирована')
    }
  }
}

export default function Story({ data, onClose }) {
  const slides = useMemo(() => makeSlides(data), [data])
  const [index, setIndex] = useState(0)
  const [notice, setNotice] = useState('')
  const touch = useRef(null)
  const move = (delta) => setIndex((value) => Math.max(0, Math.min(slides.length - 1, value + delta)))
  useEffect(() => {
    const key = (event) => { if (event.key === 'ArrowRight' || event.key === ' ') move(1); if (event.key === 'ArrowLeft') move(-1); if (event.key === 'Escape') onClose() }
    window.addEventListener('keydown', key); return () => window.removeEventListener('keydown', key)
  }, [slides.length])
  const slide = slides[index]
  const notify = (text) => { setNotice(text); setTimeout(() => setNotice(''), 2200) }
  return <main className={`story theme-${slide.theme}`} onTouchStart={(e) => { touch.current = e.touches[0].clientX }} onTouchEnd={(e) => { const d = e.changedTouches[0].clientX - touch.current; if (Math.abs(d) > 45) move(d < 0 ? 1 : -1) }}>
    <div className="story-blur a" /><div className="story-blur b" />
    <div className="progress">{slides.map((_, i) => <i key={i} className={i <= index ? 'done' : ''} />)}</div>
    <div className="story-top"><span>МИРЭА WRAPPED</span><div><button className="share" onClick={() => shareCard(data, notify)}>Поделиться</button><button onClick={() => saveCard(data)} title="Сохранить карточку">↓</button><button onClick={onClose} title="Закрыть">×</button></div></div>
    <button className="tap prev" onClick={() => move(-1)} aria-label="Предыдущая история" /><button className="tap next" onClick={() => move(1)} aria-label="Следующая история" />
    <section className="slide" key={index}><div className="slide-kicker">{slide.kicker}</div>{slide.body}<span className="site-mark">{SITE_LABEL}</span><span className="slide-count">{String(index + 1).padStart(2, '0')} / {String(slides.length).padStart(2, '0')}</span></section>
    {notice && <div className="toast">{notice}</div>}
  </main>
}
