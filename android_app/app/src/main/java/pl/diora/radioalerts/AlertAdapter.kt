package pl.diora.radioalerts

import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import androidx.core.content.ContextCompat
import androidx.recyclerview.widget.RecyclerView

class AlertAdapter : RecyclerView.Adapter<AlertAdapter.AlertViewHolder>() {

    private var items: List<AlertItem> = emptyList()

    fun submitList(newItems: List<AlertItem>) {
        items = newItems
        notifyDataSetChanged()
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): AlertViewHolder {
        val view = LayoutInflater.from(parent.context)
            .inflate(R.layout.item_alert, parent, false)
        return AlertViewHolder(view)
    }

    override fun onBindViewHolder(holder: AlertViewHolder, position: Int) {
        holder.bind(items[position])
    }

    override fun getItemCount(): Int = items.size

    class AlertViewHolder(itemView: View) : RecyclerView.ViewHolder(itemView) {
        private val container: View = itemView.findViewById(R.id.alertCardRoot)
        private val tvSeverity: TextView = itemView.findViewById(R.id.tvSeverity)
        private val tvTimestamp: TextView = itemView.findViewById(R.id.tvTimestamp)
        private val tvSummary: TextView = itemView.findViewById(R.id.tvSummary)
        private val tvQuote: TextView = itemView.findViewById(R.id.tvQuote)

        fun bind(item: AlertItem) {
            val ctx = itemView.context
            tvSeverity.text = "${item.severity} · ${item.category}"
            tvTimestamp.text = item.timestamp
            tvSummary.text = item.summary

            if (item.quote.isNotBlank()) {
                tvQuote.visibility = View.VISIBLE
                tvQuote.text = "„${item.quote}”"
            } else {
                tvQuote.visibility = View.GONE
            }

            if (item.isHighPriority) {
                container.setBackgroundResource(R.drawable.bg_alert_card_critical)
                tvSeverity.setTextColor(ContextCompat.getColor(ctx, R.color.ruby_text))
            } else {
                container.setBackgroundResource(R.drawable.bg_alert_card)
                tvSeverity.setTextColor(ContextCompat.getColor(ctx, R.color.amber_soft))
            }
        }
    }
}
