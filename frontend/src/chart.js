import { BarElement, CategoryScale, Chart as ChartJS, Legend, LinearScale, Tooltip } from 'chart.js'
import { money } from './format'

ChartJS.register(CategoryScale, LinearScale, BarElement, Tooltip, Legend)

export const barOptions = {
  responsive: true,
  maintainAspectRatio: false,
  plugins: {
    legend: { position: 'bottom' },
    tooltip: { callbacks: { label: (item) => `${item.dataset.label}: ${money(item.raw)}` } },
  },
  scales: {
    y: { beginAtZero: true, ticks: { callback: (value) => money(value) } },
  },
}

export function monthLabel(value) {
  const [year, month] = String(value).split('-').map(Number)
  if (!year || !month) return String(value)
  return new Date(year, month - 1, 1).toLocaleDateString('en-GB', { month: 'short', year: 'numeric' })
}
