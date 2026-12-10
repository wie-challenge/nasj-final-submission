import { msg } from '@/i18n/config';
import { OrderList } from '@/components/market/orders';
export default function Page() {
  return (
    <OrderList
      title={msg('Your orders')}
      description={msg('Follow every request from the moment you send it until it is delivered.')}
    />
  );
}
