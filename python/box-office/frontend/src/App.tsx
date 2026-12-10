import { useEffect } from 'react';
import { Backstage } from './backstage/Backstage';
import { BoxOffice } from './box-office/BoxOffice';
import { useRoute } from './route';

function App() {
  const route = useRoute();

  useEffect(() => {
    document.title = route.area === 'backstage' ? 'Backstage – Box Office' : 'Box Office';
  }, [route.area]);

  return route.area === 'backstage' ? <Backstage route={route} /> : <BoxOffice route={route} />;
}

export default App;
