import { cn } from '@/lib/utils'

interface TabItem<T extends string> {
  id: T
  label: string
}

interface SegmentedTabsProps<T extends string> {
  value: T
  items: TabItem<T>[]
  onChange: (value: T) => void
}

export function SegmentedTabs<T extends string>({
  value,
  items,
  onChange,
}: SegmentedTabsProps<T>) {
  return (
    <div className="grid grid-cols-3 gap-1 rounded-2xl bg-white p-1 shadow-sm">
      {items.map((item) => {
        const active = item.id === value
        return (
          <button
            key={item.id}
            type="button"
            onClick={() => onChange(item.id)}
            className={cn(
              'rounded-xl px-2 py-2 text-sm font-semibold transition',
              active ? 'bg-app-purple-soft text-app-purple' : 'text-app-muted hover:bg-gray-50',
            )}
          >
            {item.label}
          </button>
        )
      })}
    </div>
  )
}
