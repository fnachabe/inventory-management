<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error && !recommendations" class="error">{{ error }}</div>
    <div v-else>
      <!-- Budget Slider -->
      <div class="card budget-card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.budgetLabel') }}</h3>
          <span class="budget-display">{{ currencySymbol }}{{ budget.toLocaleString() }}</span>
        </div>
        <div class="budget-slider-wrap">
          <span class="slider-min">{{ currencySymbol }}0</span>
          <input
            type="range"
            class="budget-slider"
            :min="0"
            :max="maxBudget"
            :step="sliderStep"
            v-model.number="budget"
          />
          <span class="slider-max">{{ currencySymbol }}{{ maxBudget.toLocaleString() }}</span>
        </div>
      </div>

      <!-- Success banner -->
      <div v-if="orderSuccess" class="success-banner">
        <strong>{{ t('restocking.orderPlaced', { orderNumber: orderSuccess }) }}</strong>
        <span class="success-hint">{{ t('restocking.viewInOrders') }}</span>
      </div>

      <!-- Error banner (non-blocking) -->
      <div v-if="error && recommendations" class="error">{{ error }}</div>

      <!-- Stat cards summary -->
      <div v-if="recommendations" class="stats-grid">
        <div class="stat-card info">
          <div class="stat-label">{{ t('restocking.recommendedItems') }}</div>
          <div class="stat-value">{{ recommendations.item_count }}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">{{ t('restocking.totalCost') }}</div>
          <div class="stat-value">{{ currencySymbol }}{{ recommendations.total_cost.toLocaleString() }}</div>
        </div>
        <div class="stat-card success">
          <div class="stat-label">{{ t('restocking.remainingBudget') }}</div>
          <div class="stat-value">{{ currencySymbol }}{{ recommendations.remaining_budget.toLocaleString() }}</div>
        </div>
      </div>

      <!-- Recommendations table -->
      <div v-if="recommendations" class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.title') }}</h3>
          <button
            class="btn-primary"
            :disabled="!recommendations.recommended.length || submitting || !!orderSuccess"
            @click="placeOrder"
          >
            {{ submitting ? t('restocking.placing') : t('restocking.placeOrder') }}
          </button>
        </div>

        <!-- Empty state -->
        <div v-if="!recommendations.recommended.length" class="empty-state">
          {{ t('restocking.noRecommendations') }}
        </div>

        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th>{{ t('restocking.table.sku') }}</th>
                <th>{{ t('restocking.table.itemName') }}</th>
                <th>{{ t('restocking.table.warehouse') }}</th>
                <th>{{ t('restocking.table.forecastedQty') }}</th>
                <th>{{ t('restocking.table.unitCost') }}</th>
                <th>{{ t('restocking.table.lineCost') }}</th>
                <th>{{ t('restocking.table.leadTime') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in recommendations.recommended" :key="item.item_sku">
                <td><strong>{{ item.item_sku }}</strong></td>
                <td>{{ item.item_name }}</td>
                <td>{{ item.warehouse }}</td>
                <td>{{ item.forecasted_demand }}</td>
                <td>{{ currencySymbol }}{{ item.unit_cost.toLocaleString() }}</td>
                <td><strong>{{ currencySymbol }}{{ item.line_cost.toLocaleString() }}</strong></td>
                <td>{{ t('restocking.leadTimeDays', { days: item.lead_time_days }) }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <!-- Excluded items -->
        <div v-if="recommendations.excluded && recommendations.excluded.length" class="excluded-section">
          <div class="excluded-header">
            <span class="excluded-label">{{ t('restocking.overBudget') }} ({{ recommendations.excluded.length }})</span>
          </div>
          <div class="table-container">
            <table class="excluded-table">
              <thead>
                <tr>
                  <th>{{ t('restocking.table.sku') }}</th>
                  <th>{{ t('restocking.table.itemName') }}</th>
                  <th>{{ t('restocking.table.warehouse') }}</th>
                  <th>{{ t('restocking.table.forecastedQty') }}</th>
                  <th>{{ t('restocking.table.unitCost') }}</th>
                  <th>{{ t('restocking.table.lineCost') }}</th>
                  <th>{{ t('restocking.table.leadTime') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in recommendations.excluded" :key="item.item_sku" class="excluded-row">
                  <td><strong>{{ item.item_sku }}</strong></td>
                  <td>{{ item.item_name }}</td>
                  <td>{{ item.warehouse }}</td>
                  <td>{{ item.forecasted_demand }}</td>
                  <td>{{ currencySymbol }}{{ item.unit_cost.toLocaleString() }}</td>
                  <td>{{ currencySymbol }}{{ item.line_cost.toLocaleString() }}</td>
                  <td>{{ t('restocking.leadTimeDays', { days: item.lead_time_days }) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, onMounted, watch } from 'vue'
import { api } from '../api'
import { useFilters } from '../composables/useFilters'
import { useI18n } from '../composables/useI18n'

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency } = useI18n()
    const { selectedLocation, getCurrentFilters } = useFilters()

    const loading = ref(true)
    const error = ref(null)
    const recommendations = ref(null)
    const submitting = ref(false)
    const orderSuccess = ref(null)

    const budget = ref(0)
    const maxBudget = ref(100000)
    const sliderStep = ref(500)

    // Flag to suppress watcher during initial load
    let initializing = false

    const currencySymbol = computed(() => {
      return currentCurrency.value === 'JPY' ? '¥' : '$'
    })

    // Debounce timer reference
    let debounceTimer = null

    const fetchRecommendations = async () => {
      try {
        const filters = { warehouse: getCurrentFilters().warehouse }
        const data = await api.getRestockRecommendations(budget.value, filters)
        recommendations.value = data
        error.value = null
      } catch (err) {
        error.value = 'Failed to load recommendations: ' + err.message
        console.error(err)
      }
    }

    const loadInitial = async () => {
      initializing = true
      loading.value = true
      error.value = null
      orderSuccess.value = null
      try {
        const filters = { warehouse: getCurrentFilters().warehouse }
        // Fetch with very large budget to discover all items and compute slider bounds
        const allData = await api.getRestockRecommendations(100000000, filters)
        const allItems = [...(allData.recommended || []), ...(allData.excluded || [])]
        const totalLineCost = allItems.reduce((sum, item) => sum + item.line_cost, 0)
        maxBudget.value = Math.ceil(totalLineCost / 500) * 500 || 100000
        sliderStep.value = 500
        // Set budget to ~half; suppress the watcher from firing during this assignment
        budget.value = Math.round(maxBudget.value / 2 / 500) * 500

        // Fetch with the initial budget
        const initialData = await api.getRestockRecommendations(budget.value, filters)
        recommendations.value = initialData
      } catch (err) {
        error.value = 'Failed to load restocking data: ' + err.message
        console.error(err)
      } finally {
        loading.value = false
        // Allow watcher to fire again after the next tick
        setTimeout(() => { initializing = false }, 0)
      }
    }

    // Debounced watcher on budget — skip while initializing
    watch(budget, () => {
      if (initializing) return
      if (debounceTimer) clearTimeout(debounceTimer)
      debounceTimer = setTimeout(() => {
        fetchRecommendations()
      }, 300)
    })

    // Immediate watcher on warehouse filter change (no debounce needed)
    watch(selectedLocation, () => {
      if (debounceTimer) clearTimeout(debounceTimer)
      loadInitial()
    })

    const placeOrder = async () => {
      if (!recommendations.value || !recommendations.value.recommended.length) return
      submitting.value = true
      error.value = null
      try {
        const itemSkus = recommendations.value.recommended.map(r => r.item_sku)
        const result = await api.createRestockOrder({ budget: budget.value, item_skus: itemSkus })
        orderSuccess.value = result.order_number
      } catch (err) {
        error.value = 'Failed to place order: ' + err.message
        console.error(err)
      } finally {
        submitting.value = false
      }
    }

    onMounted(loadInitial)

    return {
      t,
      loading,
      error,
      recommendations,
      budget,
      maxBudget,
      sliderStep,
      currencySymbol,
      submitting,
      orderSuccess,
      placeOrder
    }
  }
}
</script>

<style scoped>
.budget-card .card-header {
  align-items: center;
}

.budget-display {
  font-size: 1.5rem;
  font-weight: 700;
  color: #2563eb;
  letter-spacing: -0.025em;
}

.budget-slider-wrap {
  display: flex;
  align-items: center;
  gap: 1rem;
  padding: 0.5rem 0;
}

.budget-slider {
  flex: 1;
  height: 6px;
  accent-color: #2563eb;
  cursor: pointer;
}

.slider-min,
.slider-max {
  font-size: 0.813rem;
  color: #64748b;
  white-space: nowrap;
}

.success-banner {
  background: #d1fae5;
  border: 1px solid #6ee7b7;
  color: #065f46;
  padding: 1rem 1.25rem;
  border-radius: 8px;
  margin-bottom: 1.25rem;
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  font-size: 0.938rem;
}

.success-hint {
  font-size: 0.813rem;
  color: #047857;
}

.btn-primary {
  background: #2563eb;
  color: white;
  border: none;
  padding: 0.625rem 1.5rem;
  border-radius: 6px;
  font-weight: 600;
  font-size: 0.938rem;
  cursor: pointer;
  transition: background 0.2s ease;
}

.btn-primary:hover:not(:disabled) {
  background: #1d4ed8;
}

.btn-primary:disabled {
  background: #94a3b8;
  cursor: not-allowed;
}

.empty-state {
  padding: 2.5rem;
  text-align: center;
  color: #64748b;
  font-size: 0.938rem;
}

.excluded-section {
  margin-top: 1.5rem;
  border-top: 1px solid #e2e8f0;
  padding-top: 1rem;
}

.excluded-header {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  margin-bottom: 0.75rem;
}

.excluded-label {
  font-size: 0.813rem;
  font-weight: 600;
  color: #94a3b8;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.excluded-table {
  opacity: 0.55;
}

.excluded-row td {
  color: #94a3b8;
}
</style>
