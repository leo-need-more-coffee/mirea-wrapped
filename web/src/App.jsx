import { useEffect, useState } from 'react'
import { pulseApi } from './api'
import { demoData } from './demoData'
import Story from './Story'

const currentYear = new Date().getMonth() >= 6 ? new Date().getFullYear() : new Date().getFullYear() - 1

function Mark() {
  return <div className="mark" aria-label="МИРЭА Wrapped"><span>MW</span><b>МИРЭА<br />WRAPPED</b></div>
}

function Shell({ children }) {
  return <main className="shell"><div className="ambient one" /><div className="ambient two" /><header><Mark /><span className="unofficial">неофициальный проект</span></header>{children}</main>
}

function Intro({ onStart, onDemo }) {
  return <Shell>
    <section className="hero">
      <div className="eyebrow">ТВОЙ УЧЕБНЫЙ ГОД · В ЦИФРАХ</div>
      <h1>КАК ПРОШЁЛ<br /><em>ТВОЙ ГОД?</em></h1>
      <p className="lead">Пары, посещаемость, любимые предметы, сессия и твой студенческий тип — в интерактивных сторис.</p>
      <div className="hero-actions"><button className="primary" onClick={onStart}>Собрать мои итоги</button><button className="ghost" onClick={onDemo}>Посмотреть демо</button></div>
      <div className="trust-row">
        <span>Пароль не сохраняется</span><span>Данные не публикуются</span><span>≈ 1 минута</span>
      </div>
      <div className="orbit-card card-a"><small>ПОСЕЩАЕМОСТЬ</small><strong>81%</strong><i>↑ это сильно</i></div>
      <div className="orbit-card card-b"><small>ПАР ЗА ГОД</small><strong>286</strong><i>каждую посчитали</i></div>
    </section>
    <footer>
      <p>Работает с данными Пульса РТУ МИРЭА. Проект не связан с университетом.</p>
      <nav className="credits" aria-label="Репозитории проекта">
        <a href="https://github.com/Pel1x1/mirea-wrapped-site" target="_blank" rel="noreferrer">GitHub проекта · Pel1x1</a>
        <span>·</span>
        <a href="https://github.com/leo-need-more-coffee/mirea-wrapped" target="_blank" rel="noreferrer">Оригинал · leo-need-more-coffee</a>
      </nav>
    </footer>
  </Shell>
}

function PrivacyNote() {
  return <div className="privacy"><span>🔒</span><p><b>Как устроен вход</b>Логин и пароль один раз передаются по HTTPS напрямую серверу входа МИРЭА. Мы не пишем их в базу, логи или файлы. После расчёта серверная сессия удаляется.</p></div>
}

function Login({ onDone, onBack }) {
  const [step, setStep] = useState('credentials')
  const [flowId, setFlowId] = useState('')
  const [authToken, setAuthToken] = useState('')
  const [form, setForm] = useState({ login: '', password: '', code: '', gender: 'm', year: currentYear, skip: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => () => { if (authToken) pulseApi.logout(authToken) }, [authToken])
  const change = (key) => (event) => setForm((value) => ({ ...value, [key]: event.target.value }))

  async function submitCredentials(event) {
    event.preventDefault(); setError(''); setBusy(true)
    try {
      const result = await pulseApi.start({ login: form.login.trim(), password: form.password })
      setFlowId(result.flowId); setForm((x) => ({ ...x, password: '' })); setStep('code')
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  async function submitCode(event) {
    event.preventDefault(); setError(''); setBusy(true)
    try {
      const result = await pulseApi.code(flowId, form.code.trim())
      setAuthToken(result.authToken); setStep('settings')
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  async function build(event) {
    event.preventDefault(); setError(''); setBusy(true); setStep('loading')
    try {
      const result = await pulseApi.wrapped(authToken, {
        gender: form.gender, year: Number(form.year),
        skip: form.skip.split(',').map((x) => x.trim()).filter(Boolean),
      })
      setAuthToken(''); onDone(result)
    } catch (e) { setError(e.message); setStep('settings') } finally { setBusy(false) }
  }

  if (step === 'loading') return <Shell><section className="flow loading"><div className="loader"><i /><i /><i /></div><h2>Считаем каждую пару</h2><p>Забираем журналы из Пульса и собираем историю. Обычно это занимает до минуты.</p></section></Shell>

  return <Shell><section className="flow">
    <button className="back" onClick={onBack}>← Назад</button>
    <div className="steps"><i className="active" /><i className={step !== 'credentials' ? 'active' : ''} /><i className={step === 'settings' ? 'active' : ''} /></div>
    {step === 'credentials' && <form onSubmit={submitCredentials}>
      <div className="eyebrow">ШАГ 1 ИЗ 3</div><h2>Войди через SSO</h2><p className="sub">Так же, как в Пульс. После входа на личную почту придёт одноразовый код.</p>
      <label>Почта МИРЭА<input type="email" value={form.login} onChange={change('login')} placeholder="student@edu.mirea.ru" autoComplete="username" required /></label>
      <label>Пароль<input type="password" value={form.password} onChange={change('password')} placeholder="••••••••••" autoComplete="current-password" required minLength="4" /></label>
      {error && <div className="error">{error}</div>}<button className="primary full" disabled={busy}>{busy ? 'Подключаемся…' : 'Получить код'}</button><PrivacyNote />
    </form>}
    {step === 'code' && <form onSubmit={submitCode}>
      <div className="eyebrow">ШАГ 2 ИЗ 3</div><h2>Проверь почту</h2><p className="sub">ЛКС отправил код на личную почту. Введи его сразу — сессия живёт несколько минут.</p>
      <label>Код подтверждения<input className="code" inputMode="numeric" autoFocus value={form.code} onChange={change('code')} placeholder="000000" required /></label>
      {error && <div className="error">{error}</div>}<button className="primary full" disabled={busy}>{busy ? 'Проверяем…' : 'Подтвердить код'}</button>
    </form>}
    {step === 'settings' && <form onSubmit={build}>
      <div className="eyebrow">ШАГ 3 ИЗ 3</div><h2>Пара настроек</h2><p className="sub">Выбери год и форму текста. Ненужные дисциплины можно исключить.</p>
      <div className="grid-two"><label>Год<select value={form.year} onChange={change('year')}>{[currentYear, currentYear - 1, currentYear - 2].map((y) => <option key={y}>{y}</option>)}</select></label><label>Текст<select value={form.gender} onChange={change('gender')}><option value="m">пришёл / провёл</option><option value="f">пришла / провела</option></select></label></div>
      <label>Не учитывать <span>(необязательно)</span><input value={form.skip} onChange={change('skip')} placeholder="Военная кафедра, Физкультура" /></label>
      {error && <div className="error">{error}</div>}<button className="primary full" disabled={busy}>Собрать итоги</button>
    </form>}
  </section></Shell>
}

export default function App() {
  const [screen, setScreen] = useState('intro')
  const [data, setData] = useState(null)
  if (screen === 'story') return <Story data={data} onClose={() => { setData(null); setScreen('intro') }} />
  if (screen === 'login') return <Login onBack={() => setScreen('intro')} onDone={(result) => { setData(result); setScreen('story') }} />
  return <Intro onStart={() => setScreen('login')} onDemo={() => { setData(demoData); setScreen('story') }} />
}
