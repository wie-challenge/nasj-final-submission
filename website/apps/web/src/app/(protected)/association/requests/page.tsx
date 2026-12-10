import { msg } from '@/i18n/config';
import { OrderList } from '@/components/market/orders';
export default function Page() {
  return (
    <OrderList
      title={msg('Requests')}
      description={msg('Requests NASJ sent to your association.')}
    />
  );
}
