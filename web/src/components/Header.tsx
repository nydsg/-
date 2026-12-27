import { useEffect, useRef, useState } from 'react'
import { NavLink, useLocation, useNavigate } from 'react-router-dom'
import { clsx } from 'clsx'
import { useAuth } from '../store/auth'

interface NavItem {
  to: string
  label: string
  icon: string
  authOnly?: boolean
  auditorOnly?: boolean
}

const NAV: NavItem[] = [
  { to: '/', label: '首页', icon: '🏠' },
  { to: '/search', label: '发现', icon: '🔍' },
  { to: '/submit', label: '投稿', icon: '⬆️' },
  { to: '/mine', label: '我的投稿', icon: '📤', authOnly: true },
  { to: '/studio', label: 'AI 工坊', icon: '✨' },
  { to: '/review', label: '审核台', icon: '🛡️', auditorOnly: true },
]

export function Header() {
  const { user, fetchMe, logout, initialized } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [keyword, setKeyword] = useState('')
  const [menuOpen, setMenuOpen] = useState(false)
  const menuRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!initialized) void fetchMe()
  }, [initialized, fetchMe])

  // 路由变化时收起用户菜单
  useEffect(() => {
    setMenuOpen(false)
  }, [location.pathname])

  // 用户菜单：点击外部 / Esc 关闭
  useEffect(() => {
    if (!menuOpen) return
    const onPointerDown = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) setMenuOpen(false)
    }
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMenuOpen(false)
    }
    document.addEventListener('mousedown', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', onPointerDown)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [menuOpen])

  const visibleNav = NAV.filter(
    (n) => (!n.authOnly || !!user) && (!n.auditorOnly || !!user?.is_auditor),
  )

  const onSearch = (e: React.FormEvent) => {
    e.preventDefault()
    const q = keyword.trim()
    navigate(q ? `/search?q=${encodeURIComponent(q)}` : '/search')
  }

  const go = (to: string) => {
    setMenuOpen(false)
    navigate(to)
  }

  return (
    <header className="sticky top-0 z-40 border-b border-ink-line/70 bg-white/85 backdrop-blur-md">
      <div className="mx-auto flex h-14 max-w-6xl items-center gap-3 px-4 sm:gap-4">
        <NavLink to="/" className="flex shrink-0 items-center gap-2" aria-label="校园创作 · AI 共治社区 首页">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand-700 text-sm font-bold text-white">
            校
          </span>
          <span className="hidden text-sm font-semibold tracking-tight text-ink sm:block">
            校园创作
            <span className="ml-1 text-[11px] font-normal text-ink-mute">AI 共治</span>
          </span>
        </NavLink>

        <nav className="hidden items-center gap-0.5 md:flex" aria-label="主导航">
          {visibleNav.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === '/'}
              className={({ isActive }) =>
                clsx(
                  'rounded-pill px-2.5 py-1.5 text-sm transition-colors xl:px-3',
                  isActive
                    ? 'bg-brand-50 font-medium text-brand-700'
                    : 'text-ink-soft hover:bg-surface-subtle hover:text-ink',
                )
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>

        <form onSubmit={onSearch} role="search" className="ml-auto flex max-w-xs flex-1 items-center">
          <div className="relative w-full">
            <label htmlFor="site-search" className="sr-only">
              搜索作品或标签
            </label>
            <input
              id="site-search"
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
              placeholder="搜索作品 / 标签"
              className="input h-9 rounded-pill pl-9 text-[13px]"
            />
            <span
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-xs text-ink-mute"
              aria-hidden="true"
            >
              🔍
            </span>
          </div>
        </form>

        {user ? (
          <div className="relative shrink-0" ref={menuRef}>
            <button
              type="button"
              onClick={() => setMenuOpen((v) => !v)}
              aria-haspopup="menu"
              aria-expanded={menuOpen}
              aria-controls="user-menu"
              aria-label={`用户菜单：${user.name}`}
              className="flex items-center gap-2 rounded-pill py-1 pl-1 pr-2 transition-colors hover:bg-surface-subtle"
            >
              {user.avatar ? (
                <img src={user.avatar} alt="" className="h-8 w-8 rounded-full object-cover" />
              ) : (
                <span className="flex h-8 w-8 items-center justify-center rounded-full bg-brand-100 text-xs font-semibold text-brand-700">
                  {user.name.slice(0, 1)}
                </span>
              )}
              <span className="hidden max-w-[6rem] truncate text-sm text-ink-soft sm:block">
                {user.name}
              </span>
              <span className="text-[10px] text-ink-mute" aria-hidden="true">▾</span>
            </button>
            {menuOpen && (
              <div
                id="user-menu"
                role="menu"
                aria-label="用户菜单"
                className="absolute right-0 mt-2 w-44 overflow-hidden rounded-xl border border-ink-line bg-white py-1 shadow-panel"
              >
                <MenuItem role="menuitem" onClick={() => go(`/u/${user.id}`)}>我的主页</MenuItem>
                <MenuItem role="menuitem" onClick={() => go('/mine')}>我的投稿</MenuItem>
                <MenuItem role="menuitem" onClick={() => go('/studio')}>AI 工坊</MenuItem>
                {user.is_auditor ? (
                  <MenuItem role="menuitem" onClick={() => go('/review')}>审核台</MenuItem>
                ) : (
                  <MenuItem role="menuitem" onClick={() => go('/review')}>申请成为审核员</MenuItem>
                )}
                <div className="my-1 h-px bg-ink-line/70" role="separator" />
                <MenuItem
                  role="menuitem"
                  onClick={() => {
                    setMenuOpen(false)
                    void (async () => {
                      try {
                        await logout()
                      } finally {
                        navigate('/login')
                      }
                    })()
                  }}
                >
                  退出登录
                </MenuItem>
              </div>
            )}
          </div>
        ) : (
          <div className="flex shrink-0 items-center gap-2">
            <NavLink to="/login" className="btn-ghost h-9 px-3 text-[13px]">
              登录
            </NavLink>
            <NavLink to="/register" className="btn-primary h-9 px-3 text-[13px]">
              注册
            </NavLink>
          </div>
        )}
      </div>

      {/* 移动端导航 */}
      <nav
        className="flex items-center gap-1 overflow-x-auto border-t border-ink-line/60 px-3 py-1.5 md:hidden"
        aria-label="移动端主导航"
      >
        {visibleNav.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.to === '/'}
            className={({ isActive }) =>
              clsx(
                'whitespace-nowrap rounded-pill px-3 py-1 text-xs',
                isActive ? 'bg-brand-50 font-medium text-brand-700' : 'text-ink-soft',
              )
            }
          >
            <span aria-hidden="true">{item.icon}</span> {item.label}
          </NavLink>
        ))}
      </nav>
    </header>
  )
}

function MenuItem({
  children,
  onClick,
  role,
}: {
  children: React.ReactNode
  onClick: () => void
  role?: string
}) {
  return (
    <button
      type="button"
      role={role}
      onClick={onClick}
      className="block w-full px-4 py-2 text-left text-sm text-ink-soft transition-colors hover:bg-surface-subtle hover:text-brand-700"
    >
      {children}
    </button>
  )
}
