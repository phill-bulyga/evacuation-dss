import { createTheme } from '@mui/material/styles'

export const theme = createTheme({
  palette: {
    mode: 'light',
    primary: { main: '#135e72' },
    secondary: { main: '#d18739' },
    background: { default: '#f4f7f5', paper: '#ffffff' },
    text: { primary: '#18343e', secondary: '#64767d' },
    success: { main: '#28735e' },
  },
  shape: { borderRadius: 14 },
  typography: {
    fontFamily: 'Inter, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
    h4: { fontWeight: 750, letterSpacing: '-0.03em' },
    h5: { fontWeight: 720, letterSpacing: '-0.02em' },
    h6: { fontWeight: 700 },
    button: { textTransform: 'none', fontWeight: 650 },
  },
  components: {
    MuiCard: { styleOverrides: { root: { boxShadow: '0 14px 45px rgba(18, 52, 60, 0.06)', border: '1px solid #e4ebe8' } } },
    MuiButton: { defaultProps: { disableElevation: true } },
  },
})
