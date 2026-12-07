import { Navigate, type RouteObject } from 'react-router'

import { AppShell } from './components/layout/AppShell'
import { Alerts } from './routes/Alerts'
import { Backtesting } from './routes/Backtesting'
import { CompanyLayout } from './routes/Company'
import { ChartTab } from './routes/company/ChartTab'
import { AnalystsTab } from './routes/company/AnalystsTab'
import { FinancialsTab } from './routes/company/FinancialsTab'
import { PeersTab } from './routes/company/PeersTab'
import { RatiosTab } from './routes/company/RatiosTab'
import { RiskTab } from './routes/company/RiskTab'
import { SummaryTab } from './routes/company/SummaryTab'
import { ValuationTab } from './routes/company/ValuationTab'
import { Compare } from './routes/Compare'
import { DataStatus } from './routes/DataStatus'
import { Glossary } from './routes/Glossary'
import { Home, NotFound } from './routes/Home'
import { PortfolioLayout } from './routes/Portfolio'
import { AnalysisTab } from './routes/portfolio/AnalysisTab'
import { DividendsTab } from './routes/portfolio/DividendsTab'
import { PositionsTab } from './routes/portfolio/PositionsTab'
import { TransactionsTab } from './routes/portfolio/TransactionsTab'
import { Watchlist } from './routes/Watchlist'

/** Rutas de PLAN.md 2.6 (las de fase 2 y 3 se agregan después). */
export const routes: RouteObject[] = [
  {
    path: '/',
    element: <AppShell />,
    children: [
      { index: true, element: <Home /> },
      {
        path: 'empresa/:ticker',
        element: <CompanyLayout />,
        children: [
          { index: true, element: <Navigate to="resumen" replace /> },
          { path: 'resumen', element: <SummaryTab /> },
          { path: 'grafica', element: <ChartTab /> },
          { path: 'financieros', element: <FinancialsTab /> },
          { path: 'ratios', element: <RatiosTab /> },
          { path: 'valoracion', element: <ValuationTab /> },
          { path: 'riesgo', element: <RiskTab /> },
          { path: 'pares', element: <PeersTab /> },
          { path: 'analistas', element: <AnalystsTab /> },
          { path: '*', element: <Navigate to="resumen" replace /> },
        ],
      },
      { path: 'lista', element: <Watchlist /> },
      {
        path: 'portafolio',
        element: <PortfolioLayout />,
        children: [
          { index: true, element: <PositionsTab /> },
          { path: 'analisis', element: <AnalysisTab /> },
          { path: 'dividendos', element: <DividendsTab /> },
          { path: 'transacciones', element: <TransactionsTab /> },
          { path: '*', element: <Navigate to="/portafolio" replace /> },
        ],
      },
      { path: 'alertas', element: <Alerts /> },
      { path: 'backtesting', element: <Backtesting /> },
      { path: 'comparar', element: <Compare /> },
      { path: 'glosario', element: <Glossary /> },
      { path: 'datos', element: <DataStatus /> },
      { path: '*', element: <NotFound /> },
    ],
  },
]
