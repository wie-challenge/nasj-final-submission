import { msg } from '@/i18n/config';
import { OrderList } from '@/components/market/orders';
export default function Page() {
  return (
    <OrderList
      title={msg('Requests')}
      description={msg(
        'Every company request. Send each one to an association, check its quality and handle its delivery.',
      )}
    />
  );
}
