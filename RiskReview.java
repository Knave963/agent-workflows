import java.util.*;

/**
 * Synthetic marketplace example. All amounts are integer cents.
 * Every review uses one frozen order snapshot and the corresponding refund feed.
 */
public final class RiskReview {
    enum Channel { MARKET, DIRECT }

    static final class Order {
        final String id;
        final long settlement, paid;
        final Channel channel;

        Order(String id, Channel channel, long settlement, long paid) {
            if (id.trim().isEmpty() || settlement < 0 || paid < 0) {
                throw new IllegalArgumentException("Invalid order");
            }
            this.id = id;
            this.channel = Objects.requireNonNull(channel);
            this.settlement = settlement;
            this.paid = paid;
        }

        long referenceAmount() {
            switch (channel) {
                case MARKET: return settlement;
                case DIRECT: return paid;
                default: throw new IllegalStateException("Missing channel mapping");
            }
        }
    }

    static final class Refund {
        final String event, order;
        final long cents;

        Refund(String event, String order, long cents) {
            if (event.trim().isEmpty() || order.trim().isEmpty() || cents <= 0) {
                throw new IllegalArgumentException("Missing reference or invalid amount");
            }
            this.event = event;
            this.order = order;
            this.cents = cents;
        }
    }

    // Inputs are scoped to one shop. The caller must not mix merchant feeds.
    static Map<String, String> review(List<Order> snapshot, List<Refund> events) {
        Map<String, Order> orders = new HashMap<>();
        Map<String, Refund> unique = new HashMap<>();
        Map<String, Long> totals = new TreeMap<>();
        for (Order order : snapshot) {
            if (orders.putIfAbsent(order.id, order) != null) {
                throw new IllegalArgumentException("Ambiguous order snapshot");
            }
        }
        for (Refund item : events) {
            Refund old = unique.putIfAbsent(item.event, item);
            if (old != null) {
                if (!old.order.equals(item.order) || old.cents != item.cents) {
                    throw new IllegalArgumentException("Conflicting event " + item.event);
                }
                continue;
            }
            totals.merge(item.order, item.cents, Math::addExact);
        }
        Map<String, String> report = new LinkedHashMap<>();
        totals.forEach((id, amount) -> {
            Order order = orders.get(id);
            if (order == null) {
                report.put(id, "REVIEW_MISSING_ORDER");
            } else {
                long basis = order.referenceAmount();
                report.put(id, (amount > basis ? "CHECK" : "OK") +
                        " channel=" + order.channel + " refund=" + amount + " basis=" + basis);
            }
        });
        return report;
    }

    public static void main(String[] args) {
        List<Order> snapshot = Arrays.asList(
                new Order("A", Channel.MARKET, 800, 1000),
                new Order("B", Channel.DIRECT, 800, 1000));
        Refund first = new Refund("demo-1", "A", 500);
        List<Refund> events = Arrays.asList(first, first, new Refund("demo-2", "A", 400),
                new Refund("demo-3", "B", 900), new Refund("demo-4", "C", 100));
        Map<String, String> report = review(snapshot, events);
        if (!"CHECK channel=MARKET refund=900 basis=800".equals(report.get("A"))
                || !"OK channel=DIRECT refund=900 basis=1000".equals(report.get("B"))
                || !"REVIEW_MISSING_ORDER".equals(report.get("C"))) {
            throw new AssertionError(report);
        }
        try {
            review(snapshot, Arrays.asList(first, new Refund("demo-1", "A", 600)));
            throw new AssertionError("Conflicting events must fail");
        } catch (IllegalArgumentException expected) {
            if (!expected.getMessage().startsWith("Conflicting event")) throw expected;
        }
        report.forEach((id, result) -> System.out.println(id + " " + result));
    }
}
